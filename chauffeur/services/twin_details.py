"""Native drawing crops and deterministic stitching in a registered floor frame."""
import base64
import io
import logging
import math
from statistics import mean, median
from uuid import NAMESPACE_URL, uuid5

from PIL import Image, ImageDraw

from services import twin_register, twin_store
from services.twin_joints import FIXED_TILE_CONFIDENCE as FIXED_TILE_CONFIDENCE


GRID_SIZE = 2
OVERLAP = .18
PAYLOAD_CAP = 2576
# Measured 2026-12-22 with the token-count endpoint on the twin read model:
# images are billed unscaled up to ~3.57 MP (~4,760 image tokens) and are
# downscaled above it (2576 x 2000 arrives at ~0.83 linear). Stay under that
# with headroom for patch rounding, so the reply's pixels are our pixels.
PAYLOAD_PIXELS = 3_400_000
PROVIDER_PIXELS = 3_570_000
OVERVIEW_CAP = 640
LEGACY_CAP = 2576
LEGACY_MAX_CROP = math.floor(LEGACY_CAP * 300 / 250)
LINE_TOLERANCE = .20  # feet
JOIN_TOLERANCE = .08
MIN_TILE_CONFIDENCE = .5
CALIBRATION_TOLERANCE = .5  # feet
STAIR_MARK_MARGIN = 2  # feet beyond the flight ends and sides
logger = logging.getLogger(__name__)


def pixel_box(box, size):
    return [math.floor(box[0] * size[0]), math.floor(box[1] * size[1]),
            math.ceil(box[2] * size[0]), math.ceil(box[3] * size[1])]


def _payload_scale(width, height):
    return min(1, PAYLOAD_CAP / max(width, height), math.sqrt(PAYLOAD_PIXELS / (width * height)))


def tile_grid(box, *, legacy=False, native=False):
    """Return overlapping raster boxes and a disjoint partition of ownership."""
    x0, y0, x1, y1 = box
    width, height = x1 - x0, y1 - y0
    columns = rows = 1
    if legacy:
        longest = max(width, height)
        if longest > LEGACY_MAX_CROP:
            columns = rows = max(GRID_SIZE, math.ceil(longest * (1 + OVERLAP) / (LEGACY_MAX_CROP - 2)))
    else:
        # Keep at least 225 effective DPI on a 300 DPI master. For masters
        # already limited by the PDF renderer's long edge, keep native pixels.
        minimum = 1 if native else .75
        while True:
            w = math.ceil(width / columns) + min(2, columns - 1) * round(width * OVERLAP / (2 * columns))
            h = math.ceil(height / rows) + min(2, rows - 1) * round(height * OVERLAP / (2 * rows))
            if _payload_scale(w, h) >= minimum:
                break
            if w >= h:
                columns += 1
            else:
                rows += 1
    xs = [round(x0 + width * i / columns) for i in range(columns + 1)]
    ys = [round(y0 + height * i / rows) for i in range(rows + 1)]
    mx = round(width * OVERLAP / (2 * columns))
    my = round(height * OVERLAP / (2 * rows))
    return [{'box': [max(x0, a - mx), max(y0, b - my), min(x1, c + mx), min(y1, d + my)],
             'owned': [a, b, c, d]}
            for b, d in zip(ys, ys[1:]) for a, c in zip(xs, xs[1:]) if a < c and b < d]


def affine(box, size, reg):
    origin = twin_register.apply(reg, box[:2])
    end_x = twin_register.apply(reg, [box[2], box[1]])
    end_y = twin_register.apply(reg, [box[0], box[3]])
    return {'origin': origin, 'x': [(b - a) / size[0] for a, b in zip(origin, end_x)],
            'y': [(b - a) / size[1] for a, b in zip(origin, end_y)]}


def to_feet(transform, point):
    return [o + x * point[0] + y * point[1]
            for o, x, y in zip(transform['origin'], transform['x'], transform['y'])]


def to_pixels(transform, point):
    dx, dy = (b - a for a, b in zip(transform['origin'], point))
    ax, ay = transform['x']
    bx, by = transform['y']
    det = ax * by - bx * ay
    return [(by * dx - bx * dy) / det, (ax * dy - ay * dx) / det]


def _encode(image):
    with io.BytesIO() as output:
        image.save(output, format='PNG')
        return {'mime': 'image/png', 'b64': base64.b64encode(output.getvalue()).decode('ascii')}


def _raster(master, box, limit):
    image = master.crop(tuple(box))
    image.thumbnail((limit, limit), Image.Resampling.LANCZOS)
    return image


def _detail_raster(master, box):
    image = master.crop(tuple(box))
    scale = _payload_scale(*image.size)
    if scale < 1:
        image.thumbnail(tuple(max(1, math.floor(side * scale)) for side in image.size), Image.Resampling.LANCZOS)
    return image


def tile_reads(row, reg, *, legacy=False):
    """Yield images and provenance for one registered floor view."""
    with twin_store._master_image(row['source'], row['page']) as master:
        floor = pixel_box(row.get('box') or [0, 0, 1, 1], master.size)
        with _raster(master, floor, OVERVIEW_CAP) as overview:
            for index, tile in enumerate(tile_grid(floor, legacy=legacy, native=max(master.size) >= 7199), 1):
                box = tile['box']
                with _detail_raster(master, box) as image, overview.convert('RGB') as marked:
                    size = list(image.size)
                    highlight = [(v - floor[i % 2]) * overview.size[i % 2] /
                                 (floor[i % 2 + 2] - floor[i % 2]) for i, v in enumerate(box)]
                    ImageDraw.Draw(marked).rectangle(highlight, outline='red', width=2)
                    owned = [(v - box[i % 2]) * size[i % 2] /
                             (box[i % 2 + 2] - box[i % 2]) for i, v in enumerate(tile['owned'])]
                    yield [_encode(image), _encode(marked)], {
                        'sheet': row['source'], 'page': row['page'], 'box': box, 'tile': index,
                        'size': size, 'owned': owned, 'pixel_to_feet': affine(box, size, reg),
                        'coordinates': 'pixels'}


def resize_view(view, size):
    """Restore the coordinate frame for the actual sent raster."""
    frame = view['pixel_to_feet']
    transform = {**frame, **{axis: [v * old / new for v in frame[axis]]
                             for axis, old, new in zip(('x', 'y'), view['size'], size)}}
    resized = {**view, 'size': size, 'pixel_to_feet': transform}
    if 'owned' in view:
        resized['owned'] = [v * size[i % 2] / view['size'][i % 2] for i, v in enumerate(view['owned'])]
    return resized


def legacy_tile_view(view):
    """Restore the image frame used by recordings from before the payload cap."""
    box = view['box']
    width, height = box[2] - box[0], box[3] - box[1]
    # Match Pillow's original bounding thumbnail and its aspect rounding.
    with Image.new('L', (width, height)) as image:
        image.thumbnail((LEGACY_CAP, LEGACY_CAP), Image.Resampling.NEAREST)
        size = list(image.size)
    return resize_view(view, size)


def stair_crop(row, reg, stair, reference=None):
    margin = stair['width'] / 2 + STAIR_MARK_MARGIN
    a, b = stair['from'], stair['to']
    corners = [[x, y] for x in (min(a[0], b[0]) - margin, max(a[0], b[0]) + margin)
               for y in (min(a[1], b[1]) - margin, max(a[1], b[1]) + margin)]
    pixels = [twin_register.invert(reg, p) for p in corners]
    with twin_store._master_image(row['source'], row['page']) as master:
        floor = pixel_box(row.get('box') or [0, 0, 1, 1], master.size)
        box = [max(floor[0], math.floor(min(p[0] for p in pixels))),
               max(floor[1], math.floor(min(p[1] for p in pixels))),
               min(floor[2], math.ceil(max(p[0] for p in pixels))),
               min(floor[3], math.ceil(max(p[1] for p in pixels)))]
        if box[2] <= box[0] or box[3] <= box[1]:
            return None
        # Keep source pixels for alignment, and cap the shared output frame.
        with (_detail_raster(master, box) if reference is None else master.crop(tuple(box))) as image:
            transform = affine(box, image.size, reg)
            view = {'sheet': row['source'], 'page': row['page'], 'box': box,
                    'size': list(image.size), 'pixel_to_feet': transform}
            if reference is None:
                return _encode(image), view
            # PIL maps output pixels back to this sheet's crop. Keep every
            # stair observation in the lower image's pixel frame.
            frame = reference['pixel_to_feet']
            origin, x, y = [to_pixels(transform, to_feet(frame, p))
                            for p in ([0, 0], [1, 0], [0, 1])]
            matrix = [v for i in range(2) for v in (x[i] - origin[i], y[i] - origin[i], origin[i])]
            with image.transform(tuple(reference['size']), Image.Transform.AFFINE, matrix,
                                 Image.Resampling.BICUBIC, fillcolor='white') as aligned:
                return _encode(aligned), {**view, 'size': reference['size'], 'pixel_to_feet': frame}


def _confidence(item):
    return item.get('confidence', 0)


def _chart(wall, point):
    a, b = wall['from'], wall['to']
    length = math.dist(a, b)
    ux, uy = ((b[i] - a[i]) / length for i in (0, 1))
    dx, dy = (point[i] - a[i] for i in (0, 1))
    return dx * ux + dy * uy, abs(dx * uy - dy * ux)


def _join(a, b):
    if a['exterior'] != b['exterior'] or a['class'] != b['class']:
        return False
    start, end = (_chart(a, b[key]) for key in ('from', 'to'))
    if max(start[1], end[1]) > LINE_TOLERANCE:
        return False
    low, high = sorted([start[0], end[0]])
    overlap = min(math.dist(a['from'], a['to']), high) - max(0, low)
    if overlap <= 0:
        # A small empty strip can be a door jamb. Require a common junction
        # observation to join separated traces.
        touching = min(math.dist(a[x], b[y]) for x in ('from', 'to') for y in ('from', 'to'))
        if touching > 1e-6 and not (touching <= JOIN_TOLERANCE and any(
                math.dist(x, y) <= JOIN_TOLERANCE for x in a.get('junctions', [])
                for y in b.get('junctions', []))):
            return False
    if abs(end[0] - start[0]) < .985 * math.dist(b['from'], b['to']):
        return False
    origin = a['from']
    length = math.dist(origin, a['to'])
    direction = [(b - a) / length for a, b in zip(origin, a['to'])]
    a['from'], a['to'] = [[x + t * u for x, u in zip(origin, direction)]
                         for t in (min(0, low), max(length, high))]
    a['images'].extend(image for image in b['images'] if image not in a['images'])
    a['junctions'] = a.get('junctions', []) + b.get('junctions', [])
    if '_aliases' in a:
        a['_aliases'].extend(b['_aliases'])
    return True


def _joined_runs(runs):
    while runs:
        run = runs.pop(0)
        previous = None
        while previous != len(runs):
            previous = len(runs)
            runs = [candidate for candidate in runs if not _join(run, candidate)]
        yield run


def _stable_id(kind, level, *geometry):
    return f'{kind}:{uuid5(NAMESPACE_URL, repr((kind, level, geometry))).hex}'


def _evidence(view, *points):
    evidence = {k: view[k] for k in ('sheet', 'page', 'box', 'tile') if k in view}
    evidence['pixels'] = list(points)
    return evidence


def _owned(view, *pixels):
    if 'owned' not in view:
        return True
    x0, y0, x1, y1 = view['owned']
    if len(pixels) == 1:
        (x, y), = pixels
        return x0 <= x < x1 and y0 <= y < y1
    # Clip the trace against the owned rectangle. Retain the observed overlap
    # on the original trace so its neighbour can corroborate a continuation.
    (ax, ay), (bx, by) = pixels
    lo, hi = 0, 1
    for start, end, low, high in ((ax, bx, x0, x1), (ay, by, y0, y1)):
        if abs(end - start) < 1e-9:
            if not low <= start < high:
                return False
            continue
        enter, leave = sorted(((low - start) / (end - start), (high - start) / (end - start)))
        lo, hi = max(lo, enter), min(hi, leave)
    return hi > lo


def _axis_lines(segments):
    axes = [[], []]
    for a, b in segments:
        dx, dy = (abs(x - y) for x, y in zip(a, b))
        axis = int(dx > dy)
        if min(dx, dy) <= LINE_TOLERANCE and max(dx, dy) > 1:
            lo, hi = sorted((a[1 - axis], b[1 - axis]))
            axes[axis].append(((a[axis] + b[axis]) / 2, (lo, hi)))
    for i, lines in enumerate(axes):
        groups = []
        for position, span in sorted(lines):
            if not groups or position - groups[-1][0][0] > LINE_TOLERANCE:
                groups.append([])
            groups[-1].append((position, span))
        axes[i] = {mean(x for x, _ in group): [span for _, span in group] for group in groups}
    return axes


def _calibrate_tile(level, view, answer, perimeter, notes):
    """Check the sent frame and, for oversized recordings, the provider frame."""
    transform = view['pixel_to_feet']
    label = f"{level}, sheet {view['page']}, tile {view['tile']}"
    if not perimeter or 'size' not in view:
        logger.info('Floor detail %s: perimeter not checked', label)
        return 1

    width, height = view['size']
    crop = {'owned': [-1, -1, width + 1, height + 1]}
    fixed = _axis_lines((w['from'], w['to']) for w in perimeter if _owned(
        crop, to_pixels(transform, w['from']), to_pixels(transform, w['to'])))
    exterior = [w for w in answer.get('walls', []) if w['class'] == 'solid' and w['exterior']
                and w.get('confidence', 1) >= MIN_TILE_CONFIDENCE]

    def matches(scale):
        seen = _axis_lines(tuple(to_feet(transform, [v / scale for v in w[end]])
                                 for end in ('from', 'to')) for w in exterior)
        result = []
        for observed, settled in zip(seen, fixed):
            errors = {}
            for position, spans in observed.items():
                candidates = [(abs(position - line), line) for line, runs in settled.items()
                              if abs(position - line) <= 1
                              and any(max(a, c) <= min(b, d) + LINE_TOLERANCE
                                      for a, b in spans for c, d in runs)]
                if candidates:
                    error, line = min(candidates)
                    errors[line] = min(error, errors.get(line, math.inf))
            result.append(list(errors.values()))
        return result

    def close_counts(errors):
        return [sum(error <= LINE_TOLERANCE * 2 for error in axis) for axis in errors]

    scale, chosen = 1, matches(1)
    provider_scale = math.sqrt(PROVIDER_PIXELS / (width * height))
    if provider_scale < 1:
        candidate = matches(provider_scale)
        counts = close_counts(candidate)
        if min(counts) >= 2 and sum(counts) > sum(close_counts(chosen)):
            scale, chosen = provider_scale, candidate
            if notes is not None:
                notes.append(f'Review floor detail on {label}: applied provider pixel scale {scale:.4f}.')

    errors = chosen[0] + chosen[1]
    if len(errors) < 3:
        logger.info('Floor detail %s: perimeter not checked (%d matched lines)', label, len(errors))
        return scale
    residual = median(errors)
    logger.info('Floor detail %s: pixel scale %.4f, median perimeter residual %.3f ft', label, scale, residual)
    if residual > CALIBRATION_TOLERANCE:
        if notes is not None:
            notes.append(f'Review floor detail on {label}: tile skipped, perimeter residual {residual:.2f} ft.')
        return None
    return scale


def stitch(level, tiles, *, building=None, perimeter_walls=(), notes=None):
    """Unify observed runs, keeping tile-local host references through joins."""
    runs, openings, perimeter = [], [], []
    held_back = 0
    for index, (view, answer) in enumerate(sorted(tiles, key=lambda pair: (
            pair[0]['sheet'], pair[0]['page'], pair[0]['tile'], pair[0]['box']))):
        transform = view['pixel_to_feet']
        pixels = view.get('coordinates') == 'pixels'
        scale = _calibrate_tile(level, view, answer, perimeter_walls, notes) if pixels else 1
        if scale is None:
            continue

        def pair(point):
            if not pixels:
                return to_pixels(transform, point), point
            sent = [v / scale for v in point]
            return sent, to_feet(transform, sent)

        for wall in answer.get('walls', []):
            pa, a = pair(wall['from'])
            pb, b = pair(wall['to'])
            if wall['class'] != 'solid' or math.dist(a, b) < .01 or not _owned(view, pa, pb):
                continue
            if wall.get('confidence', 1) < MIN_TILE_CONFIDENCE:
                held_back += 1
                continue
            (a, pa), (b, pb) = sorted(((a, pa), (b, pb)))
            row = {**wall, 'from': a, 'to': b, 'level': level, 'images': [_evidence(view, pa, pb)],
                   '_aliases': [(index, wall['id'])] if wall.get('id') else []}
            if 'junctions' in wall:
                row['junctions'] = [pair(p)[1] for p in wall['junctions']]
            runs.append(row)
        for opening in answer.get('openings', []):
            pixel, centre = pair(opening['centre'])
            if not _owned(view, pixel):
                continue
            if opening.get('confidence', 1) < MIN_TILE_CONFIDENCE:
                held_back += 1
                continue
            evidence = _evidence(view, pixel)
            if opening.get('swing'):
                evidence['swing'] = opening['swing']
            openings.append({**opening, 'centre': centre, '_host': (index, opening.get('wall')),
                             'images': [evidence]})
    walls, aliases = [], {}
    runs.sort(key=lambda w: (-_confidence(w), -math.dist(w['from'], w['to']), w['from'], w['to']))
    for run in _joined_runs(runs):
        run['id'] = _stable_id('wall', level, building, *run['from'], *run['to'], run['exterior'])
        for alias in run.pop('_aliases'):
            aliases.setdefault(alias, run['id'])
        (perimeter if run['exterior'] else walls).append(run)
    kept = []
    for opening in sorted(openings, key=lambda o: -_confidence(o)):
        host = aliases.get(opening.pop('_host'), opening.get('wall'))
        opening['wall'] = host
        wall = next((w for w in walls + perimeter if w['id'] == host), None)
        if wall:
            opening['at'], _ = _chart(wall, opening['centre'])
        duplicate = next((o for o in kept if host and host == o['wall'] and opening['kind'] == o['kind']
                          and math.dist(o['centre'], opening['centre']) <
                          (o['width'] + opening['width']) / 2), None)
        if duplicate:
            duplicate['images'].extend(opening['images'])
            continue
        opening['id'] = _stable_id('opening', level, building, opening['kind'], host, *opening['centre'])
        kept.append(opening)
    return {'walls': walls, 'openings': kept, 'perimeter': perimeter, 'held_back': held_back}


def stair_orientation(stair, answer, lower, upper, *, transform=None, notes=None, direction=None):
    """Translate crop evidence into the standard arrow and arrival inputs."""
    views = answer.get('views', [])
    def end(point):
        if point is None:
            return None
        distance = {key: math.dist(stair[key], point) for key in ('from', 'to')}
        near, far = sorted(distance, key=distance.get)
        radius = max(stair['width'], .25 * math.dist(stair['from'], stair['to']))
        return near if distance[near] <= radius and 2 * distance[near] < distance[far] else None

    def feet(point):
        return to_feet(transform, point) if transform else point

    length = math.dist(stair['from'], stair['to'])
    if length <= 0:
        return None
    def score(view, confidence):
        return view.get(confidence, _confidence(view))

    for view in views:
        marks = []
        if score(view, 'landing_confidence') >= .6 and 'open_landing' in view:
            marks.append(view['open_landing'])
        if score(view, 'arrow_confidence') >= .6:
            marks.extend(view[key] for key in ('arrow_start', 'arrow_tip') if key in view)
        if max(score(view, field) for field in ('confidence', 'landing_confidence', 'arrow_confidence')) >= .6:
            marks.extend(mark[key] for mark in view.get('breaks', []) for key in ('from', 'to'))
        for mark in marks:
            along, across = _chart(stair, feet(mark))
            if not (-STAIR_MARK_MARGIN <= along <= length + STAIR_MARK_MARGIN
                    and across <= stair['width'] / 2 + STAIR_MARK_MARGIN):
                if notes is not None:
                    notes.append(f"Review stair {stair['id']}: detail marks fell outside the settled stair box.")
                return None

    def best(field, confidence, matches):
        for view in sorted(views, key=lambda v: score(v, confidence), reverse=True):
            if score(view, confidence) >= .6 and matches(view) and field in view:
                point = feet(view[field])
                if end(point):
                    return point, view
        return None, {}

    arrival, landing = best('open_landing', 'landing_confidence', lambda v: v.get('level') == upper)
    if arrival is None:
        arrival, landing = best('open_landing', 'landing_confidence',
                          lambda v: v.get('role') == 'above' and v.get('same_aperture'))
    top = end(arrival)
    if direction is not None and top is not None:
        direction[top] = score(landing, 'landing_confidence')
    entry, arrow = best('arrow_start', 'arrow_confidence', lambda v: v.get('level') == lower)
    if entry is not None:
        bottom = end(entry)
        opposite = 'from' if bottom == 'to' else 'to'
        advances = True
        if 'arrow_tip' in arrow:
            tip = feet(arrow['arrow_tip'])
            run = [b - a for a, b in zip(stair[bottom], stair[opposite])]
            advances = sum(d * (b - a) for d, a, b in zip(run, entry, tip)) >= 0
        if advances and direction is not None:
            direction[opposite] = max(direction.get(opposite, 0), score(arrow, 'arrow_confidence'))
        if top is not None and (bottom == top or not advances):
            confidence = score(landing, 'landing_confidence')
            if (landing.get('level') != upper or confidence < .7
                    or confidence - score(arrow, 'arrow_confidence') < .1 - 1e-9):
                if notes is not None:
                    notes.append(f"Review stair {stair['id']}: the upper landing and the lower UP arrow disagree.")
                return None
            if notes is not None:
                note = f"Review stair {stair['id']}: upper landing overruled arrow."
                if note not in notes:
                    notes.append(note)
    return {'up_end': top, 'arrives_at': arrival} if top is not None else None
