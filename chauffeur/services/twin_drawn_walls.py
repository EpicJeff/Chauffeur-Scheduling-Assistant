"""Find orthogonal wall ink in a registered floor-plan image."""

import base64
from bisect import bisect_left, bisect_right
from collections import Counter, defaultdict
from dataclasses import dataclass, replace
import heapq
from itertools import count
import math

import numpy as np
from PIL import Image


def ink_map(image, px_per_ft, *, box=None):
    """Pack the presence of ink in quarter-foot cells, in master coordinates."""
    x0, y0, x1, y1 = box if box is not None else (0, 0, *image.size)
    cell = .25 * px_per_ft
    width, height = x1 - x0, y1 - y0
    cols, rows = math.ceil(width / cell), math.ceil(height / cell)
    if min(width, height, cell) <= 0 or cols * rows > 16_000_000:
        raise ValueError('The drawing scale cannot be used for an ink map.')
    with image.crop((x0, y0, x1, y1)) as crop:
        mask = _ink(_greyscale(crop), px_per_ft)
    x = np.floor(np.arange(cols) * cell).astype(np.intp)
    y = np.floor(np.arange(rows) * cell).astype(np.intp)
    cells = np.maximum.reduceat(np.maximum.reduceat(mask, y, axis=0), x, axis=1)
    return {'origin': [x0, y0], 'cell': cell, 'size': [cols, rows], 'extent': [width, height],
            'bits': base64.b64encode(np.packbits(cells)).decode('ascii')}


def ink_reader(record):
    """Decode a map once and sample flat-ended bands in master pixels."""
    cols, rows = record['size']
    cell = record['cell']
    if min(cols, rows, cell) <= 0 or cols * rows > 16_000_000:
        raise ValueError('Invalid drawing ink map.')
    bits = np.frombuffer(base64.b64decode(record['bits'], validate=True), dtype=np.uint8)
    if len(bits) != (cols * rows + 7) // 8:
        raise ValueError('Invalid drawing ink map length.')
    cells = np.unpackbits(bits, count=cols * rows).reshape((rows, cols))
    origin = np.asarray(record['origin'])
    extent = np.asarray(record['extent'])

    def band(a, b, width):
        a, b = np.asarray(a) - origin, np.asarray(b) - origin
        length = math.dist(a, b)
        if not length:
            return False, False
        direction = (b - a) / length
        normal = np.array([-direction[1], direction[0]])
        corners = np.asarray([p + sign * normal * width / 2 for p in (a, b) for sign in (-1, 1)])
        low, high = corners.min(axis=0), corners.max(axis=0)
        complete = bool(np.all(low >= -1e-6) and np.all(high <= extent + 1e-6))
        x0, y0 = np.maximum(0, np.floor(low / cell)).astype(int)
        x1, y1 = np.minimum((cols, rows), np.ceil(high / cell)).astype(int)
        if x1 <= x0 or y1 <= y0:
            return False, True
        x, y = (np.arange(x0, x1) + .5) * cell - a[0], (np.arange(y0, y1) + .5) * cell - a[1]
        along = x[None, :] * direction[0] + y[:, None] * direction[1]
        across = x[None, :] * normal[0] + y[:, None] * normal[1]
        band_mask = (along >= 0) & (along <= length) & (abs(across) <= width / 2)
        count = np.count_nonzero(band_mask)
        ink = np.count_nonzero(cells[y0:y1, x0:x1][band_mask])
        # A few crossing marks are expected. Continuous ink in the band is
        # evidence to preserve a wall even when the wall detector missed it.
        return complete and count > 0, ink <= .05 * count

    return band


@dataclass
class _Stroke:
    low: int
    high: int
    start: float
    end: float
    coverage: float

    @property
    def at(self):
        return (self.low + self.high) / 2

    @property
    def length(self):
        return self.end - self.start


@dataclass
class _Wall:
    low: float
    high: float
    start: float
    end: float
    coverage: float
    style: str
    contacts: tuple = (0, 0)
    repeated: bool = False
    faces: tuple = ()
    common: float = 0
    pattern: tuple | None = None
    contested: bool = False

    @property
    def at(self):
        return (self.low + self.high) / 2

    @property
    def thickness(self):
        return self.high - self.low

    @property
    def length(self):
        return self.end - self.start


def _ink(image, scale):
    """Subtract smoothly varying paper, then put the cut above scan noise."""
    width, height = image.size
    cell = max(24, 3 * scale)
    cells = (max(1, round(width / cell)), max(1, round(height / cell)))
    paper = image.resize(cells, Image.Resampling.BOX).resize(image.size, Image.Resampling.BILINEAR)
    grey, paper = np.asarray(image), np.asarray(paper)
    step = max(1, math.isqrt(grey.size // 40000))
    sample = np.subtract(paper[::step, ::step], grey[::step, ::step], dtype=np.int16)
    middle = np.median(sample)
    noise = 1.4826 * np.median(np.abs(sample - middle))
    cutoff = max(3, round(middle + 4.5 * noise))
    mask = np.empty(grey.shape, dtype=bool)
    for y in range(0, height, 256):
        rows = slice(y, y + 256)
        mask[rows] = np.subtract(paper[rows], grey[rows], dtype=np.int16) >= cutoff
    return mask


def _skew(mask):
    """Find the angle that concentrates ink into the strongest row/column projections."""
    stride = max(1, int(mask.sum()) // 24000)
    xs, ys, seen = [], [], 0
    for y in range(0, mask.shape[0], 128):
        rows, columns = np.nonzero(mask[y:y + 128])
        sample = slice((-seen) % stride, None, stride)
        xs.append(columns[sample].copy())
        ys.append(rows[sample] + y)
        seen += len(rows)
    if seen < 20:
        return 0
    x, y = np.concatenate(xs), np.concatenate(ys)

    def score(degrees):
        sine = math.sin(math.radians(degrees))
        cosine = math.cos(math.radians(degrees))
        total = 0
        for projection in (x * cosine + y * sine, y * cosine - x * sine):
            for offset in (0, .25, .5, .75):
                bins = np.rint(projection + offset).astype(np.int32)
                counts = np.bincount(bins - bins.min())
                total += counts @ counts
        return total

    coarse = max(range(-12, 13), key=lambda i: score(i / 4)) * 10
    fine = max(range(max(-120, coarse - 10), min(120, coarse + 10) + 1),
               key=lambda i: score(i / 40)) * 5
    best = max(range(max(-600, fine - 4), min(600, fine + 4) + 1),
               key=lambda i: score(i / 200))
    return best / 200 if abs(best) >= 10 and score(best / 200) > 1.005 * score(0) else 0


def _deskew(mask):
    """Return the rectified mask and its Pillow affine map back to the crop."""
    angle = math.radians(_skew(mask))
    if not angle:
        return mask, (1, 0, 0, 0, 1, 0)
    height, width = mask.shape
    c, s = math.cos(angle), math.sin(angle)
    w = math.ceil(width * c + height * abs(s))
    h = math.ceil(height * c + width * abs(s))
    to_source = (c, -s, (width - c * w + s * h) / 2,
                 s, c, (height - s * w - c * h) / 2)
    page = Image.fromarray(mask).convert("L")
    straight = page.transform((w, h), Image.Transform.AFFINE, to_source,
                              resample=Image.Resampling.BILINEAR)
    return np.asarray(straight) >= 64, to_source


def _dash_runs(starts, ends, scale):
    """Find runs in repeated mark-gap-mark patterns, ignoring crossing hairlines."""
    lengths = ends - starts
    marks = np.flatnonzero(lengths >= max(3, .16 * scale))
    if len(marks) < 3:
        return None
    mark_starts = starts[marks]
    lengths = lengths[marks]
    periods = mark_starts[1:] - mark_starts[:-1]
    gaps = periods - lengths[:-1]
    valid = ((gaps >= max(2, round(.10 * scale))) & (gaps <= 1.5 * scale)
             & (gaps >= .12 * periods) & (periods <= 3.5 * scale))
    tolerance = np.maximum(2, .18 * periods[:-1])
    changes_in_length = np.abs(lengths[1:] - lengths[:-1])
    regular = (valid[:-1] & valid[1:] & (np.abs(periods[1:] - periods[:-1]) <= tolerance)
               & (changes_in_length[:-1] <= tolerance) & (changes_in_length[1:] <= tolerance))
    hits = np.flatnonzero(regular)
    if not len(hits):
        return None
    changes = np.zeros(len(starts) + 1, dtype=int)
    np.add.at(changes, marks[hits], 1)
    np.add.at(changes, marks[hits + 2] + 1, -1)
    # The prefix sum masks each complete train, including hits from crossing lines.
    return np.cumsum(changes[:-1]) == 0


def _row_runs(edges, scale):
    """Bridge small dropouts and discard trains of regularly broken ink."""
    if not len(edges):
        return
    if len(edges) == 2:
        start, end = map(int, edges)
        if end - start >= max(4, .38 * scale):
            yield start, end - 1, 1
        return
    ends = edges[1::2]
    starts = edges[::2]
    if len(starts) >= 3:
        keep = _dash_runs(starts, ends, scale)
        if keep is not None:
            starts, ends = starts[keep], ends[keep]
            if not len(starts):
                return
    max_gap = max(1, math.floor(scale / 4 + .5))
    separated = starts[1:] - ends[:-1] > max_gap
    min_ink = max(4, .38 * scale)
    if separated.all():
        for start, end in zip(starts, ends):
            if end - start >= min_ink:
                yield int(start), int(end) - 1, 1
        return
    separated = np.flatnonzero(separated)
    splits = np.empty(len(separated) + 2, dtype=np.intp)
    splits[0], splits[-1] = 0, len(starts)
    splits[1:-1] = separated + 1
    firsts, lasts = splits[:-1], splits[1:] - 1
    long = ends[lasts] - starts[firsts] >= min_ink
    for first, last in zip(firsts[long], lasts[long]):
        start, end = int(starts[first]), int(ends[last])
        if first == last:
            yield start, end - 1, 1
        else:
            marks = ends[first:last + 1] - starts[first:last + 1]
            coverage = int(marks.sum()) / (end - start)
            if coverage >= .76:
                yield start, end - 1, coverage


def _strokes(mask, scale):
    """Combine adjacent long runs with compatible extents into strokes."""
    groups = []
    previous = []
    height, width = mask.shape
    for y in range(0, height, 128):
        block = mask[y:y + 128]
        padded = np.zeros((len(block), width + 2), dtype=bool)
        padded[:, 1:-1] = block
        transitions = np.flatnonzero(padded[:, 1:] != padded[:, :-1])
        row, edges = np.divmod(transitions, width + 1)
        cuts = np.searchsorted(row, np.arange(len(block) + 1))
        last_row = -1
        for offset in np.flatnonzero(cuts[1:] != cuts[:-1]):
            if offset != last_row + 1:
                previous = []
            last_row = offset
            at = y + offset
            current = []
            previous_ends = [entry[1] for entry in previous]
            claimed = set()
            for start, end, fill in _row_runs(edges[cuts[offset]:cuts[offset + 1]], scale):
                best, best_overlap = None, 0
                i = bisect_left(previous_ends, start)
                while i < len(previous) and previous[i][0] <= end:
                    other_start, other_end, group = previous[i]
                    overlap = min(end, other_end) - max(start, other_start) + 1
                    longer = max(end - start, other_end - other_start) + 1
                    if group not in claimed and overlap / longer >= .78 and overlap > best_overlap:
                        best, best_overlap = group, overlap
                    i += 1
                if best is None:
                    best = len(groups)
                    groups.append([])
                groups[best].append((at, start, end, fill))
                claimed.add(best)
                current.append((start, end, best))
            previous = current
        if last_row != len(block) - 1:
            previous = []
    strokes = []
    for group in groups:
        if len(group) == 1:
            row, start, end, fill = group[0]
            strokes.append(_Stroke(row, row, start, end, fill))
        else:
            rows, starts, ends, fills = zip(*group)
            strokes.append(_Stroke(rows[0], rows[-1], float(np.median(starts)),
                                   float(np.median(ends)), sum(fills) / len(fills)))
    by_position = _Lines(sorted(strokes, key=lambda stroke: (stroke.at, stroke.start)))
    return _join_steps(by_position, scale)


def _join_steps(lines, scale):
    """Follow a hairline where the end steps to an adjacent pixel track."""
    consumed = set()
    result = []
    for i in sorted(range(len(lines.strokes)), key=lambda i: lines.strokes[i].length, reverse=True):
        if i in consumed:
            continue
        consumed.add(i)
        stroke = lines.strokes[i]
        nearby = lines.between(stroke.low - 2, stroke.high + 2)
        for j, other in nearby:
            if j in consumed or stroke.length <= 1.25 * other.length:
                continue
            separation = max(stroke.low, other.low) - min(stroke.high, other.high)
            if separation > 1:
                continue
            overlap = min(stroke.end, other.end) - max(stroke.start, other.start)
            if (abs(stroke.at - other.at) <= 2 and stroke.high - stroke.low <= 2
                    and other.high - other.low <= 2 and overlap >= max(1, .06 * scale)):
                start, end = min(stroke.start, other.start), max(stroke.end, other.end)
                added = end - start - stroke.length
                if added > 0:
                    coverage = (stroke.coverage * stroke.length + other.coverage * added) / (end - start)
                    stroke = replace(stroke, start=start, end=end, coverage=coverage)
                consumed.add(j)
            elif overlap > .85 * other.length:
                consumed.add(j)
        result.append(stroke)
    return sorted(result, key=lambda stroke: (stroke.at, stroke.start))


class _Lines:
    def __init__(self, strokes):
        self.strokes = strokes
        self.positions = [stroke.at for stroke in strokes]

    def between(self, low, high):
        for index in range(bisect_left(self.positions, low), len(self.positions)):
            if self.positions[index] > high:
                break
            yield index, self.strokes[index]


def _crosses(lines, at, lo, hi, tolerance):
    return [(i, line) for i, line in lines.between(at - tolerance, at + tolerance)
            if line.start <= lo + tolerance and line.end >= hi - tolerance]


def _exclude_panel(lines, excluded, left, top, right, bottom, slack):
    for axis, (p0, p1, a0, a1) in enumerate((
        (top, bottom, left, right), (left, right, top, bottom)
    )):
        excluded[axis].update(i for i, line in lines[axis].between(p0 - slack, p1 + slack)
                              if line.start >= a0 - slack and line.end <= a1 + slack)


def _sheet_rules(lines, width, height, scale):
    """Remove enclosing page rules and ruled title panels in the margins."""
    excluded = [set(), set()]
    tolerance = max(2, scale * .15)
    for top_i, top in lines[0].between(0, .14 * height):
        if top.length < .72 * width:
            continue
        for bottom_i, bottom in lines[0].between(.86 * height, height):
            if min(bottom.length, top.length) < .72 * width:
                continue
            if max(abs(top.start - bottom.start), abs(top.end - bottom.end)) > tolerance:
                continue
            left = _crosses(lines[1], top.start, top.at, bottom.at, tolerance)
            right = _crosses(lines[1], top.end, top.at, bottom.at, tolerance)
            if not left or not right:
                continue
            excluded[0].update((top_i, bottom_i))
            excluded[1].update(i for i, _ in left + right)
            # A closed panel in a narrow strip, with two sides supplied by the frame.
            for near, far in ((top, bottom), (bottom, top)):
                inner_limit = near.at + .21 * (far.at - near.at)
                for _, edge in lines[0].between(*sorted((near.at, inner_limit))):
                    if not 2 * scale < edge.length < .62 * top.length:
                        continue
                    if abs(edge.end - top.end) <= tolerance:
                        other_end = edge.start
                    elif abs(edge.start - top.start) <= tolerance:
                        other_end = edge.end
                    else:
                        continue
                    low, high = sorted((near.at, edge.at))
                    if high - low < scale or not _crosses(lines[1], other_end, low, high, tolerance):
                        continue
                    _exclude_panel(lines, excluded, edge.start, low, edge.end, high, tolerance)
    for low, high in ((0, .19 * height), (.81 * height, height)):
        for i, top in lines[0].between(low, high):
            if i in excluded[0] or not 2 * scale <= top.length <= .62 * width:
                continue
            if top.start > .20 * width and top.end < .80 * width:
                continue
            rules = [(j, line) for j, line in lines[0].between(top.at + tolerance, high)
                     if abs(top.start - line.start) <= tolerance
                     and abs(top.end - line.end) <= tolerance]
            for _, bottom in reversed(rules[2:]):
                if (_crosses(lines[1], top.start, top.at, bottom.at, tolerance)
                        and _crosses(lines[1], top.end, top.at, bottom.at, tolerance)):
                    _exclude_panel(lines, excluded, top.start, top.at, top.end, bottom.at, tolerance)
                    break
    return excluded


def _repeat_group(lines, first, following, slack, scale):
    """Follow a pitch across clipped or missing treads when enough others agree."""
    _, anchor = first
    spacing = following[1].at - anchor.at
    tolerance = min(spacing * .35, max(1.1, spacing * .17))
    interrupted = .75 * scale <= spacing <= 1.05 * scale
    group = [first, following]
    expected = anchor.at + 2 * spacing
    missed = False
    while True:
        matches = [(i, line) for i, line in lines.between(expected - tolerance, expected + tolerance)
                   if _repeat_extent(anchor, line, slack, interrupted)]
        if matches:
            group.append(min(matches, key=lambda item: abs(item[1].at - expected)))
            missed = False
        elif missed or not interrupted:
            break
        else:
            missed = True
        expected += spacing
    strict = all(_repeat_extent(anchor, line, slack, False) for _, line in group)
    expected_span = (len(group) - 1) * spacing
    if len(group) >= 4 or (len(group) == 3 and strict and group[-1][1].at - anchor.at <= expected_span + tolerance):
        return group
    return []


def _repeat_extent(first, second, slack, interrupted):
    ends = abs(first.start - second.start), abs(first.end - second.end)
    if max(ends) <= slack:
        return True
    overlap = min(first.end, second.end) - max(first.start, second.start)
    return interrupted and min(ends) <= slack and overlap >= .65 * max(first.length, second.length)


def _repeats(lines, scale):
    """Mark equal-spacing groups and the stringers that end at their treads."""
    repeat = [defaultdict(list), defaultdict(list)]
    slack = max(2, .16 * scale)
    for axis, parallel in enumerate(lines):
        visited = set()
        for i, stroke in enumerate(parallel.strokes):
            if i in visited or stroke.length < 1.5 * scale:
                continue
            neighbours = parallel.between(stroke.at + 2, stroke.at + 1.05 * scale)
            for j, following in neighbours:
                if not _repeat_extent(stroke, following, slack, following.at - stroke.at >= .75 * scale):
                    continue
                group = _repeat_group(parallel, (i, stroke), (j, following), slack, scale)
                if not group:
                    continue
                first, last = group[0][1].at, group[-1][1].at
                for k, _ in group:
                    repeat[axis][k].append((first, last, stroke.start, stroke.end))
                    visited.add(k)
                if len(group) >= 4:
                    for edge, inside in ((stroke.start, stroke.end), (stroke.end, stroke.start)):
                        for k, line in _crosses(lines[1 - axis], edge, first, last, slack):
                            if abs(line.start - first) <= slack and abs(line.end - last) <= slack:
                                repeat[1 - axis][k].append((*sorted((edge, inside)), first, last))
                break
    return repeat


def _shallow_boxes(lines, scale):
    """Find casework faces from the two short returns of a shallow rectangle."""
    excluded = [set(), set()]
    slack = max(2, scale * .21)
    for axis, parallel in enumerate(lines):
        cross = lines[1 - axis]
        for i, first in enumerate(parallel.strokes):
            if first.length < 1.5 * scale:
                continue
            for j, second in parallel.between(first.at + 1.5 * scale - 1, first.at + 2.5 * scale + 1):
                start, end = max(first.start, second.start), min(first.end, second.end)
                if end - start < 1.5 * scale:
                    continue
                low, high = first.at, second.at
                # A return drawn over an attached wall can end at either face.
                if first.start < start - slack and first.end > end + slack:
                    low = next((line.at for _, line in parallel.between(low - 14 * scale / 12, low - .28 * scale)
                                if line.start <= start and line.end >= end), low)
                if second.start < start - slack and second.end > end + slack:
                    high = max((line.at for _, line in parallel.between(high + .28 * scale, high + 14 * scale / 12)
                                if line.start <= start and line.end >= end), default=high)
                returns = [
                    [(k, line) for k, line in _crosses(cross, edge, first.at, second.at, slack)
                     if low - slack <= line.start and line.end <= high + slack]
                    for edge in (start, end)
                ]
                if not all(returns):
                    continue
                for k, line in ((i, first), (j, second)):
                    if abs(line.start - start) <= slack and abs(line.end - end) <= slack:
                        excluded[axis].add(k)
                for side in returns:
                    excluded[1 - axis].update(k for k, _ in side)
    return excluded


def _leaf_faces(mask, lines, scale):
    """Find a door leaf's two thin rails and closed ends in the ink itself."""
    excluded = set()
    slack = max(2, round(.22 * scale))
    for i, first in enumerate(lines.strokes):
        if not 1.6 * scale <= first.length <= 9 * scale or first.high - first.low > 2:
            continue
        for j, second in lines.between(first.at + max(2, .08 * scale), first.at + .23 * scale):
            if (second.high - second.low > 2 or abs(first.start - second.start) > slack
                    or abs(first.end - second.end) > slack):
                continue
            top, bottom = math.ceil(first.at), math.floor(second.at) + 1

            def cap(at):
                left, right = max(0, round(at) - slack), round(at) + slack + 1
                return mask[top:bottom, left:right].mean(axis=0).max() >= .85

            if cap((first.start + second.start) / 2) and cap((first.end + second.end) / 2):
                excluded.update((i, j))
    return excluded


def _title_bands(lines, dimensions, scale):
    """Exclude compact margin lettering with aligned filled stems and crossbars."""
    excluded = [set(), set()]
    slack = max(2, .13 * scale)
    for axis, strokes in enumerate(lines):
        along = dimensions[axis]
        for i, stem in enumerate(strokes.strokes):
            if (i in excluded[axis] or not 1.25 * scale <= stem.length <= 3.25 * scale
                    or not .28 * scale <= stem.high - stem.low + 1 <= .95 * scale
                    or (.19 * along < stem.start and stem.end < .81 * along)):
                continue
            aligned = [other for _, other in strokes.between(stem.at + .45 * scale, stem.at + 8 * scale)
                       if .28 * scale <= other.high - other.low + 1 <= .95 * scale
                       and _repeat_extent(stem, other, slack, False)]
            if len(aligned) < 3:
                continue
            high = aligned[-1].high + 1
            bars = [(j, bar) for j, bar in lines[1 - axis].between(stem.start - slack, stem.end + slack)
                    if .28 * scale <= bar.high - bar.low + 1 <= .95 * scale
                    and .7 * scale <= bar.length <= 3.25 * scale and bar.start >= stem.low - slack
                    and bar.end <= high + .8 * scale]
            if len(bars) >= 2:
                bounds = (stem.start, stem.low, stem.end, high + .8 * scale)
                if axis:
                    bounds = (bounds[1], bounds[0], bounds[3], bounds[2])
                _exclude_panel(lines, excluded, *bounds, slack)
    return excluded


def _has_ticks(mask, line, cross, scale):
    step = max(1, round(.12 * scale))
    if line.low < step or line.high + step >= mask.shape[0]:
        return False
    start, end = int(line.start), int(line.end) + 1
    before = mask[line.low - step, start:end]
    after = mask[line.high + step, start:end]
    if not before.any() or not after.any():
        return False
    padding = np.pad(before, (2 * step, 2 * step))
    near = padding[:len(before)].copy()
    for shift in range(1, 4 * step + 1):
        near |= padding[shift:shift + len(before)]
    marks = np.flatnonzero(near & after) + start
    if not len(marks):
        return False
    groups = np.split(marks, np.flatnonzero(np.diff(marks) > 2 * step) + 1)
    ticks = []
    for group in groups:
        if group[-1] - group[0] > 3 * step:
            continue
        at = (group[0] + group[-1]) / 2
        column = round(at)
        reach = max(step + 1, round(.33 * scale))
        # A perpendicular rule can be longer than a tick but too broken to
        # appear in the cross-axis strokes (for instance a dashed roof line).
        straight = any(
            0 <= outer < mask.shape[0]
            and mask[min(outer, inner):max(outer, inner) + 1, column].all()
            for inner, outer in ((line.low, line.low - reach), (line.high, line.high + reach))
        )
        if not straight and not _crosses(cross, at, line.at - .30 * scale, line.at + .30 * scale,
                                         2 * step):
            ticks.append(at)
    return len(ticks) >= 3 or (len(ticks) == 2 and ticks[0] - start < .45 * scale
                               and end - ticks[-1] < .45 * scale)


def _candidates(mask, lines, cross, ruled, fixtures, repeated, scale):
    minimum, maximum = 3.5 * scale / 12, 14 * scale / 12
    min_pair = .4 * scale
    usable = {}
    walls = []
    for i, stroke in enumerate(lines.strokes):
        if i in ruled or i in fixtures or stroke.length + 1 < min_pair:
            continue
        width = stroke.high - stroke.low + 1
        if minimum - .5 <= width <= maximum + .5 and width >= 3:
            if stroke.length >= 1.5 * scale and i not in repeated:
                walls.append(_Wall(stroke.low - .5, stroke.high + .5, stroke.start, stroke.end,
                                   stroke.coverage, "solid"))
        elif width < minimum and not _has_ticks(mask, stroke, cross, scale):
            usable[i] = stroke

    for i, first in usable.items():
        for j, second in lines.between(first.at + minimum - .5, first.at + maximum + .5):
            if j not in usable or i == j:
                continue
            start, end = max(first.start, second.start), min(first.end, second.end)
            if end - start + 1 < min_pair:
                continue
            pattern = None
            if i in repeated and j in repeated:
                for group in repeated[i]:
                    low, high, _, _ = group
                    if group in repeated[j] and (first.at == low or second.at == high):
                        pattern = (low, high)
                        break
                if pattern is None:
                    continue
            elif any(lo + 1 < second.at < hi - 1 and min(end, b) > max(start, a)
                     for lo, hi, a, b in repeated.get(i, ())):
                continue
            elif any(lo + 1 < first.at < hi - 1 and min(end, b) > max(start, a)
                     for lo, hi, a, b in repeated.get(j, ())):
                continue
            walls.append(_Wall(first.at, second.at, start, end,
                               min(first.coverage, second.coverage), "pair",
                               repeated=i in repeated or j in repeated, faces=(i, j), pattern=pattern))
    return walls


def _repeat_ends(wall, cross, scale):
    """Keep an edge of a repeat if two perpendicular walls join it from outside."""
    low, high = wall.pattern
    slack = .3 * scale
    at = (wall.low + wall.high) / 2
    if wall.low == low:
        outside = at - .75 * scale
    else:
        outside = at + .75 * scale
    lo, hi = sorted((at, outside))
    return all(any(
        not other.repeated and other.low - slack <= endpoint <= other.high + slack
        and other.start <= lo + slack and other.end >= hi - slack
        for other in cross
    ) for endpoint in (wall.start, wall.end))


def _rank(wall, scale):
    evidence = min(24, wall.length / scale) * wall.coverage * (.2 + wall.common)
    return wall.style == "solid", not wall.repeated, evidence * (1 + .06 * sum(wall.contacts))


def _same_track(first, second):
    return abs(first.at - second.at) <= 2 and abs(first.thickness - second.thickness) <= 2


def _merge_tracks(walls, scale):
    """Join overlapping or touching rows from neighbouring pixel tracks."""
    tracks = defaultdict(list)
    for wall in sorted(walls, key=lambda wall: wall.start):
        band = math.floor(wall.at / 3)
        for nearby in range(band - 1, band + 2):
            match = next((other for other in reversed(tracks[nearby])
                          if wall.start <= other.end + 1 and _same_track(wall, other)), None)
            if match is not None:
                best = max((match, wall), key=lambda item: _rank(item, scale))
                tracks[nearby].remove(match)
                wall = replace(best, start=match.start, end=max(match.end, wall.end))
                band = math.floor(wall.at / 3)
        tracks[band].append(wall)
    return [wall for track in tracks.values() for wall in track]


def _select(walls, scale):
    """Let an uncovered piece compete on its own evidence after clipping."""
    selected = defaultdict(list)
    accepted = []
    tie = count()

    def entry(wall):
        return tuple(-value for value in _rank(wall, scale)), next(tie), wall

    queue = [entry(wall) for wall in walls if wall.length >= 1.5 * scale]
    heapq.heapify(queue)
    while queue:
        _, _, wall = heapq.heappop(queue)
        first, last = math.floor(wall.low / scale), math.floor(wall.high / scale)
        nearby = range(math.floor((wall.low - .25) / scale), math.floor((wall.high + .25) / scale) + 1)
        hit = next((other for band in nearby for other in selected[band]
                    if not _same_track(wall, other) and _overlap(wall, other, .25 * scale)), None)
        if hit is not None:
            for start, end in ((wall.start, hit.start), (hit.end, wall.end)):
                if end - start >= 1.5 * scale:
                    contacts = (wall.contacts[0] if start == wall.start else 0,
                                wall.contacts[1] if end == wall.end else 0)
                    part = replace(wall, start=start, end=end, contacts=contacts,
                                   contested=wall.contested or bool(set(wall.faces).intersection(hit.faces)))
                    heapq.heappush(queue, entry(part))
            continue
        accepted.append(wall)
        for band in range(first, last + 1):
            selected[band].append(wall)
    return _merge_tracks(accepted, scale)


def _overlap(first, second, along):
    return (min(first.high, second.high) >= max(first.low, second.low) - .25
            and min(first.end, second.end) - max(first.start, second.start) >= along)


def _short_pieces(walls, accepted, scale):
    inch = scale / 12
    carriers = _Lines(sorted(accepted, key=lambda wall: wall.at))
    selected = defaultdict(list)
    parts = []
    for wall in sorted(walls, key=lambda wall: _rank(wall, scale), reverse=True):
        if wall.style != "pair" or wall.repeated or wall.length >= 1.5 * scale:
            continue
        nearby = [other for _, other in carriers.between(wall.at - inch, wall.at + inch)]
        if any(_overlap(wall, other, .01) for other in nearby):
            continue
        first, last = math.floor((wall.low - .25) / scale), math.floor((wall.high + .25) / scale)
        if any(_overlap(wall, other, .01) for band in range(first, last + 1) for other in selected[band]):
            continue
        if any(abs(wall.thickness - other.thickness) <= inch
               and 0 <= max(wall.start, other.start) - min(wall.end, other.end) <= 8 * scale
               for other in nearby):
            parts.append(wall)
            for band in range(first, last + 1):
                selected[band].append(wall)
    return parts


def _choose(lists, lines, scale):
    """Score length, coverage and sheet thickness, with a small contact bonus."""
    lists = [[wall for wall in walls
              if wall.pattern is None or _repeat_ends(wall, lists[1 - axis], scale)]
             for axis, walls in enumerate(lists)]
    histogram = Counter()
    for walls in lists:
        long_walls = [wall for wall in walls if not wall.repeated and wall.length >= 1.5 * scale]
        shared = Counter(face for wall in long_walls for face in wall.faces)
        for wall in long_walls:
            alternatives = max((shared[face] for face in wall.faces), default=1)
            histogram[round(wall.thickness)] += min(12, wall.length / scale) * wall.coverage / alternatives
    radius = max(1, round(scale / 20))
    common = {k: sum(histogram[j] for j in range(k - radius, k + radius + 1))
              for k in range(max(1, round(14 * scale / 12) + 2))}
    peak = max(common.values(), default=0)
    result = []
    slack = max(1.5, .14 * scale)
    for axis, walls in enumerate(lists):
        cross = sorted((wall for wall in lists[1 - axis] if not wall.repeated),
                       key=lambda wall: wall.low)
        positions = [wall.low for wall in cross]

        def touches(stroke, at):
            first = bisect_left(positions, at - slack - 14 * scale / 12 - 1)
            last = bisect_right(positions, at + slack)
            return any(other.high >= at - slack and other.start - slack <= stroke.at <= other.end + slack
                       for other in cross[first:last])

        for wall in walls:
            wall.common = common.get(round(wall.thickness), 0) / peak if peak else .5
            if wall.faces:
                faces = [lines[axis].strokes[i] for i in wall.faces]
                wall.contacts = (
                    sum(abs(stroke.start - wall.start) <= slack and touches(stroke, wall.start) for stroke in faces),
                    sum(abs(stroke.end - wall.end) <= slack and touches(stroke, wall.end) for stroke in faces),
                )

        accepted = _select(walls, scale)
        accepted.extend(_short_pieces(walls, accepted, scale))
        result.append(sorted(accepted, key=lambda wall: (wall.at, wall.start)))
    return result


def _confidence(wall, scale):
    """Use ink continuity (40%), thickness support (40%) and length to 6 ft (20%).

    Thickness with less than a third of the peak support and pieces clipped by
    a better pair on the same face stay below .60. Repeated ink reduces the score.
    """
    score = .40 * wall.coverage + .40 * wall.common + .20 * min(1, wall.length / (6 * scale))
    if wall.repeated:
        score *= .77
    if wall.common < 1 / 3 or wall.contested:
        score = min(score, .59)
    return round(score, 4)


def _greyscale(image):
    if image.mode.startswith("I") or image.mode == "F":
        values = np.asarray(image)
        low, high = image.getextrema()
        if not (math.isfinite(low) and math.isfinite(high)):
            finite = np.isfinite(values)
            low = np.min(values, where=finite, initial=np.inf)
            high = np.max(values, where=finite, initial=-np.inf)
        grey = np.full(values.shape, 255, dtype=np.uint8)
        if high > low:
            for y in range(0, image.height, 256):
                rows = slice(y, y + 256)
                normalized = (values[rows].astype(np.float64) - low) * (255 / (high - low))
                grey[rows] = np.where(np.isfinite(normalized), normalized, 255).astype(np.uint8)
        return Image.fromarray(grey)
    if any(band in ("A", "a") for band in image.getbands()) or "transparency" in image.info:
        rgba = image.convert("RGBA") if image.mode != "La" else image.convert("LA").convert("RGBA")
        grey = Image.new("L", image.size, 255)
        grey.paste(rgba.convert("L"), mask=rgba.getchannel("A"))
        return grey
    return image if image.mode == "L" else image.convert("L")


def find(image, px_per_ft, *, box=None) -> list[dict]:
    """Walls drawn on one plan sheet, in the pixels of the image passed in."""
    if not isinstance(image, Image.Image):
        return []
    try:
        scale = float(px_per_ft)
        width, height = image.size
        x0, y0, x1, y1 = (0, 0, width, height) if box is None else box
        if not math.isfinite(scale) or scale <= 0:
            return []
        if not (0 <= x0 < x1 <= width and 0 <= y0 < y1 <= height):
            return []
        x0, y0, x1, y1 = map(math.ceil, (x0, y0, x1, y1))
    except (ValueError, TypeError, OverflowError):
        return []
    if x1 == x0 or y1 == y0 or max(x1 - x0, y1 - y0) < 1.5 * scale or 14 * scale / 12 < 1:
        return []
    if box is not None:
        image = image.crop((x0, y0, x1, y1))
    mask = _ink(_greyscale(image), scale)
    if not mask.any():
        return []
    mask, (a, b, c, d, e, f) = _deskew(mask)
    axes = (mask, mask.T)
    lines = [_Lines(_strokes(view, scale)) for view in axes]
    ruled = _sheet_rules(lines, mask.shape[1], mask.shape[0], scale)
    repeated = _repeats(lines, scale)
    fixtures = _shallow_boxes(lines, scale)
    title = _title_bands(lines, mask.shape[::-1], scale)
    candidates = [_candidates(view, lines[axis], lines[1 - axis], ruled[axis] | title[axis],
                              fixtures[axis] | _leaf_faces(view, lines[axis], scale),
                              repeated[axis], scale) for axis, view in enumerate(axes)]
    result = []
    for axis, walls in enumerate(_choose(candidates, lines, scale)):
        for wall in walls:
            at = (wall.low + wall.high) / 2
            endpoints = []
            for along in (wall.start, wall.end):
                x, y = (at, along) if axis else (along, at)
                x, y = x + .5, y + .5  # Pillow affine coordinates address pixel centres.
                endpoints.append([float(a * x + b * y + c + x0 - .5),
                                  float(d * x + e * y + f + y0 - .5)])
            result.append({"from": endpoints[0], "to": endpoints[1],
                           "thickness": float(wall.thickness), "style": wall.style,
                           "confidence": _confidence(wall, scale)})
    return result
