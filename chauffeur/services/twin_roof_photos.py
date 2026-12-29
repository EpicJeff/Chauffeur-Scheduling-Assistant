"""Measure roof geometry from pixel marks and drawn opening references."""
import base64
from collections import defaultdict
from io import BytesIO
from itertools import combinations
import math
from types import SimpleNamespace

import numpy as np
from PIL import Image, ImageDraw, ImageFont

from services import twin_photo_metrology as metrology, twin_porch_photos
from services.twin_roof_derive import _SIDES, _pitch, _place, _ridge as section_ridge, _shared_edge, pitch_from_evidence
from services.twin_roof_issues import _planes


ROOF_CONTRACT = 3
UNRESOLVED_SPAN = 'the photos do not resolve both the shared ridge and the lower eave'
MAX_ERROR = 2.5
MAX_RAKE = 1.5
MAX_EAVE_OVERHANG = 1.5
_AXIS = {'x': 0, 'y': 1}
_SIDE = {side: (_AXIS[end[0]], 2 * int(end[1])) for side, end in _SIDES.items()}


MEASUREMENT_TOO_UNCERTAIN = 'the photo measurement is too uncertain'


def contexts(draft, blocks):
    geometry = twin_porch_photos.contexts(draft)
    return {'blocks': blocks, 'openings': geometry['openings'], 'ground': geometry['ground'],
            'floors': {level['id']: level['elevation'] for level in draft.get('levels', [])}}


def prompt_context(context):
    return {
        'blocks': [{key: block[key] for key in ('id', 'rect', 'level', 'storey', 'plate')}
                   for block in context['blocks']],
        'openings': twin_porch_photos.prompt_context({**context, 'porches': []})['openings'],
    }


def _visible_edge(camera, start, end):
    points = np.array([start, end], dtype=float)
    _, depths = metrology.project_with_depth(camera.params, points, camera.size)
    near = .1
    if max(depths) <= near:
        return None
    for i in range(2):
        if depths[i] < near:
            fraction = (near - depths[i]) / (depths[1 - i] - depths[i])
            points[i] += fraction * (points[1 - i] - points[i])
    pixels = metrology.project(camera.params, points, camera.size)
    if hasattr(camera, 'principal'):
        pixels += np.asarray(camera.principal)-np.asarray(camera.size)/2
    start, end = pixels
    delta = end - start
    low, high = 0., 1.
    for value, change, size in zip(start, delta, camera.size):
        if change == 0:
            if not 0 <= value < size:
                return None
            continue
        enter, leave = sorted((-value / change, (size - 1 - value) / change))
        low, high = max(low, enter), min(high, leave)
    if high > low:
        return tuple(start + low * delta), tuple(start + high * delta)
    return None


def _label_position(anchor, extent, frame, occupied):
    width, height = extent
    max_x, max_y = frame[0] - width, frame[1] - height
    if min(max_x, max_y) < 0:
        return None
    x, y = (max(0, min(limit, round(point - length / 2)))
            for point, length, limit in zip(anchor, extent, (max_x, max_y)))
    positions_x = {x, max_x, *range(0, max_x + 1, max(1, width // 2))}
    positions_y = {y, max_y, *range(0, max_y + 1, max(1, height // 2))}

    def fits(left, top):
        return all(left + width < a or left > c or top + height < b or top > d
                   for a, b, c, d in occupied)

    if fits(x, y):
        return x, y
    return min(((left, top) for left in positions_x for top in positions_y if fits(left, top)),
               key=lambda p: ((p[0] - x) ** 2 + (p[1] - y) ** 2, p[1], p[0]), default=None)


def overlay(raster, camera, blocks):
    """Draw camera-facing wall tops and block ids on a copy of the photo."""
    image = raster.convert('RGB')
    draw = ImageDraw.Draw(image)
    colours = ('#ff2d2d', '#00c8ff', '#ffe600', '#48ff48', '#ff5cff', '#ff9a1f', '#9d8bff', '#ffffff')
    font = ImageFont.load_default(max(16, image.width // 60))
    x, y = camera.params[1:3]
    labels = []
    for i, block in enumerate(blocks):
        x0, y0, x1, y1 = block['rect']
        z = block['plate']
        colour = colours[i % len(colours)]
        edges = [((x0, y0, z), (x1, y0, z), y < y0), ((x0, y1, z), (x1, y1, z), y > y1),
                 ((x0, y0, z), (x0, y1, z), x < x0), ((x1, y0, z), (x1, y1, z), x > x1)]
        visible = []
        for start, end, facing in edges:
            if facing and not _internal_edge(block, blocks, start, end) and (line := _visible_edge(camera, start, end)):
                draw.line(line, fill='black', width=6)
                draw.line(line, fill=colour, width=3)
                visible.append(line)
        if visible:
            start, end = max(visible, key=lambda line: math.dist(*line))
            labels.append((block['id'], colour, [(a + b) / 2 for a, b in zip(start, end)]))

    if not labels:
        return None
    occupied = []
    for name, colour, anchor in labels:
        a, b, c, d = draw.textbbox((0, 0), name, font=font)
        width, height = c - a + 8, d - b + 6
        position = _label_position(anchor, (width, height), image.size, occupied)
        if position is not None:
            left, top = position
            box = (left, top, left + width - 1, top + height - 1)
            occupied.append(box)
            draw.rectangle(box, fill='black')
            draw.text((left + 4 - a, top + 3 - b), name, fill=colour, font=font)
    return image


def _internal_edge(block, blocks, start, end):
    """A wall top with a same-height or taller block outside is inside the house."""
    normal = 0 if start[0] == end[0] else 1
    across = 1-normal
    at = start[normal]
    positive = abs(at-block['rect'][normal+2]) < 1e-6
    lo, hi = sorted((start[across], end[across]))
    return any(other is not block and other['plate'] >= block['plate']-1e-6
               and abs(other['rect'][normal+(0 if positive else 2)]-at) <= .01
               and min(hi, other['rect'][across+2])-max(lo, other['rect'][across]) > .01
               for other in blocks)


def _facade_camera(photo, size):
    """Adapt the window fit to the roof projector without solving again."""
    if not isinstance(photo, dict) or photo.get('used') is not True:
        return None
    try:
        params = np.asarray(photo.get('camera'), dtype=float)
    except (TypeError, ValueError, OverflowError):
        return None
    if params.shape != (9,) or not np.isfinite(params).all() or params[0] <= 0:
        return None
    return SimpleNamespace(params=np.r_[params[0]/size[0], params[1:7]], size=size,
                           principal=params[7:9])


def _opening_pixels(refs, marks):
    return {mark['id']: mark['corners'] for mark in marks if mark['id'] in refs}


def _fit_camera(refs, openings, size, ground):
    return metrology.solve_camera([refs[key] for key in openings], list(openings.values()), size, ground=ground)


def photo_overlays(context, photos, sizes, porch_openings, facade_photos=None):
    """Return successful overlay images and their indices among the clean photos."""
    refs = {ref['id']: ref for ref in context['openings']}
    images, indices = [], []
    for i, (photo, size) in enumerate(zip(photos, sizes)):
        if not porch_openings.get(i) and not (facade_photos or {}).get(i):
            continue
        try:
            camera = _facade_camera((facade_photos or {}).get(i), size)
            if camera is None:
                marks = _opening_pixels(refs, porch_openings.get(i, []))
                camera = _fit_camera(refs, marks, size, context['ground'])
            with Image.open(BytesIO(base64.b64decode(photo['b64']))) as raster, BytesIO() as buffer:
                annotated = overlay(raster, camera, context['blocks'])
                if annotated is None:
                    continue
                annotated.save(buffer, 'JPEG', quality=88)
                encoded = base64.b64encode(buffer.getvalue()).decode('ascii')
        except Exception:
            # A failed overlay still leaves the clean photo available for opening marks.
            continue
        images.append({'mime': 'image/jpeg', 'b64': encoded})
        indices.append(i)
    return images, indices


def porch_solved(context, sizes, porch_openings):
    """Photos whose porch marks already solve the camera, so nobody has to mark openings again."""
    refs, solved = {ref['id']: ref for ref in context['openings']}, []
    for i, size in enumerate(sizes):
        try:
            _roof_camera(refs, porch_openings.get(i, []), [], size, context['ground'])
        except (ValueError, np.linalg.LinAlgError):
            continue
        solved.append(i)
    return solved


def _roof_camera(refs, porch_marks, roof_marks, size, ground):
    porch = _opening_pixels(refs, porch_marks)
    roof = _opening_pixels(refs, roof_marks)
    combined = roof | porch
    candidates, seen, failure = [], [], None
    for marks in (combined, porch, roof):
        if marks in seen or not marks:
            continue
        seen.append(marks)
        try:
            candidates.append(_fit_camera(refs, marks, size, ground))
        except (ValueError, np.linalg.LinAlgError) as exc:
            failure = exc
    if not candidates:
        raise failure or ValueError('not enough opening marks to solve the camera')
    return max(candidates, key=lambda camera: (len(camera.used), -camera.residual))


def _area(rect):
    return (rect[2] - rect[0]) * (rect[3] - rect[1])


def _overlap(a, b):
    return math.prod(max(0, min(a[i + 2], b[i + 2]) - max(a[i], b[i])) for i in (0, 1))


def _direction(block):
    if block.get('low_side'):
        return 'yx'[_AXIS[block['low_side'][0]]]
    x0, y0, x1, y1 = block['rect']
    return block.get('ridge') or ('x' if x1 - x0 >= y1 - y0 else 'y')


def span_block(members, blocks, *, ridge=None):
    """Return a rectangular carrier for a connected set of roof blocks."""
    if len(members) < 2:
        return None
    largest = max(members, key=lambda b: _area(b['rect']))
    lowest = min(members, key=lambda b: b['plate'])
    ridge = ridge or _direction(largest)
    along = _AXIS[ridge]
    rects = [b['rect'] for b in members]
    for i in (along, along + 2):
        if max(r[i] for r in rects) - min(r[i] for r in rects) > 1.5:
            return None
    reached = [rects[0]]
    pending = rects[1:]
    while pending:
        attached = [r for r in pending if any(_shared_edge(r, s, gap_tolerance=1e-6) for s in reached)]
        if not attached:
            return None
        reached.extend(attached)
        pending = [r for r in pending if r not in attached]
    union = [min(r[0] for r in rects), min(r[1] for r in rects),
             max(r[2] for r in rects), max(r[3] for r in rects)]
    # Measure union occupancy, allowing the same snap tolerance as roof blocks.
    xs, ys = (sorted({r[i + d] for r in rects for d in (0, 2)}) for i in (0, 1))
    coverage = sum((b - a) * (d - c) for a, b in zip(xs, xs[1:]) for c, d in zip(ys, ys[1:])
                   if any(r[0] <= a and b <= r[2] and r[1] <= c and d <= r[3] for r in rects))
    if coverage < .95 * _area(union) or any(b not in members and _overlap(union, b['rect']) > 0 for b in blocks):
        return None
    return {key: lowest[key] for key in ('level', 'storey', 'plate')} | {
        'rect': union, 'id': largest['id'], 'ridge': ridge, 'members': [b['id'] for b in members]}


def _combine(marks):
    if any(abs(a - b) > math.hypot(ea, eb) for (a, ea), (b, eb) in combinations(marks, 2)):
        raise ValueError('the photos disagree')
    value, error = metrology.weighted_estimate(marks)
    if error > MAX_ERROR:
        raise ValueError(MEASUREMENT_TOO_UNCERTAIN)
    return value, error


def _line(camera, points, axis, coordinate, *, plane_error=0):
    world, errors, height_error, level_error = metrology.vertical_hits(
        camera, points, axis, coordinate, plane_error=plane_error)
    return world, errors, (float(world[:, 2].mean()), height_error), level_error


def _ridge(camera, mark, block, direction):
    along = _AXIS[direction]
    axis = 1 - along
    rect = block['rect']
    low = block.get('low_side')
    centre = (rect[axis] + rect[axis + 2]) / 2
    if low and direction == _direction(block):
        centre = rect[axis + (2 if low.endswith('0') else 0)]
    world, errors, height, level_error = _line(camera, mark['points'], axis, centre)
    discrepancy = abs(world[1, 2] - world[0, 2]) / max(.01, level_error)
    inside = all(rect[along] - error - MAX_RAKE <= point <= rect[along + 2] + error + MAX_RAKE
                 for point, error in zip(world[:, along], errors[:, along]))
    return world, errors, height, discrepancy, inside


def _classify(block, positions, axis, messages, rake_ends=None):
    lo, hi = block['rect'][axis], block['rect'][axis + 2]
    width = block['rect'][3 - axis] - block['rect'][1 - axis]
    ends = {}
    for slot, values in positions.items():
        wall = (lo, hi)[slot]
        try:
            value, error = _combine(values)
        except ValueError as exc:
            messages.append(f'{exc} about a ridge end')
            continue
        inset = (value - wall) * (1 if slot == 0 else -1)
        end = 'xy'[axis] + str(slot)
        if -(error + MAX_RAKE) <= inset <= error:
            ends[end] = 'gable'
            if rake_ends is not None and inset < -error:
                rake_ends.add(end)
        elif inset > error and inset >= width / 8:
            ends[end] = 'hip'
    return ends


def _eave_offset(height, plate, pitch):
    """Signed distance from the heights a visible eave can have."""
    return max(0, height - plate) + min(0, height - plate + MAX_EAVE_OVERHANG * pitch / 12)


def _measure(block, views, messages, notes, *, rake_ends=None, check_pitch=True, remarks=None):
    direction, rect = _direction(block), block['rect']
    along = _AXIS[direction]
    heights, numbers = [], []
    ends, eaves = defaultdict(list), defaultdict(list)
    for camera, mark, number, diagnostic in views:
        height = None
        seen_ends = {}
        if ridge := mark.get('ridge'):
            candidates = {}
            for axis in (direction, 'yx'[along]):
                try:
                    candidates[axis] = _ridge(camera, ridge, block, axis)
                except ValueError:
                    continue
            current = candidates.get(direction)
            alternate = candidates.get('yx'[along])
            if (not block.get('low_side') and alternate and alternate[4] and alternate[3] <= 1
                    and alternate[2][1] <= MAX_ERROR
                    and (not current or not current[4] or current[3] > 2)):
                messages.append('the marked ridge fits the other direction better')
            elif current and current[4] and current[3] <= 2:
                world, errors, height, _, _ = current
                if not block.get('low_side'):
                    for rank, i in enumerate(np.argsort(world[:, along])):
                        if ridge['ends_seen'][i]:
                            seen_ends[rank] = float(world[i, along]), float(errors[i, along])
            else:
                messages.append('a ridge mark could not be measured reliably')
        peak = mark.get('peak')
        if peak and not block.get('low_side'):
            axis, edge = _SIDE[peak['side']]
            if axis == along:
                try:
                    world, errors, peak_height, _ = _line(
                        camera, [peak['point']], axis, rect[axis + edge], plane_error=MAX_RAKE)
                    across = 1 - along
                    centre = (rect[across] + rect[across + 2]) / 2
                    # A gable on another part of the wall is not the block ridge.
                    if abs(world[0, across] - centre) <= errors[0, across] + MAX_RAKE:
                        if height and abs(height[0] - peak_height[0]) > math.hypot(height[1], peak_height[1]):
                            messages.append('the ridge and peak marks disagree')
                            height = None
                        else:
                            diagnostic['usable_peak'] = True
                            seen_ends[edge // 2] = rect[axis + edge], MAX_RAKE
                            if not height or peak_height[1] < height[1]:
                                height = peak_height
                except ValueError:
                    pass
        if height:
            heights.append(height)
            numbers.append(number)
            diagnostic['ridge'] = {'height': height[0], 'error': height[1]}
            for end, estimate in seen_ends.items():
                ends[end].append(estimate)
        marked_eaves = {}
        for eave in mark.get('eaves', []):
            axis, edge = _SIDE[eave['side']]
            if axis == along or block.get('low_side') and _SIDES[eave['side']] != block['low_side']:
                continue
            try:
                _, _, value, _ = _line(camera, eave['points'], axis, rect[axis + edge])
            except ValueError:
                continue
            side = eave['side']
            if side not in marked_eaves or value[1] < marked_eaves[side][1]:
                marked_eaves[side] = value
        for side, value in marked_eaves.items():
            eaves[side].append(value)
        if marked_eaves:
            diagnostic['eaves'] = {side: {'height': value, 'error': error}
                                   for side, (value, error) in marked_eaves.items()}
    measured = None
    if heights:
        try:
            height, error = _combine(heights)
        except ValueError as exc:
            messages.append(str(exc))
        else:
            run = (rect[3 - along] - rect[1 - along]) / (1 if block.get('low_side') else 2)
            pitch = 12 * (height - block['plate']) / run
            pitch_error = error * 12 / run
            if check_pitch and (height <= block['plate'] or abs(_pitch(pitch) - pitch) > pitch_error):
                notes.append({'block': block['id'], 'text': 'The marked ridge implies an impossible roof pitch.'})
            else:
                measured = {'height': height, 'error': error, 'pitch': _pitch(pitch), 'pitch_error': pitch_error,
                            'ridge': direction, 'ends': _classify(block, ends, along, messages, rake_ends),
                            'eaves': {}, 'photos': list(dict.fromkeys(numbers))}
    pitch = measured['pitch'] if measured else block.get('pitch', pitch_from_evidence(
        'shed' if block.get('low_side') else 'gable')[0])
    for side, values in eaves.items():
        try:
            value, error = _combine(values)
        except ValueError as exc:
            messages.append(f'{exc} about the {side} eave')
            continue
        if measured:
            measured['eaves'][side] = {'height': value, 'error': error}
        offset = _eave_offset(value, block['plate'], pitch)
        if abs(offset) > error:
            direction_word = 'lower' if offset < 0 else 'higher'
            messages.append(f'the {side} eave looks {direction_word} than the wall top in the drawings')
            if remarks is not None:
                remarks.add(messages[-1])
    return measured


def clears_upper_floor(section, members, floors, *, allowance=0):
    """Test four feet of clearance above each upper footprint, less any refit allowance."""
    planes = _planes(section)
    for member in members:
        if member['level'] == section['level']:
            continue
        x0, y0, x1, y1 = member['rect']
        floor = floors.get(member['level'])
        # Ends can meet a gable wall at the same plan coordinate. Both of
        # the member's eave lines still need room across their full length.
        if floor is None or min(a * x + b * y + c for a, b, c in planes
                                for x in (x0, x1) for y in (y0, y1)) < floor + 4 - allowance:
            return False
    return True


def _span_conflict(ids, claims, breaks):
    return (any(pair <= ids for pair in breaks)
            or any(other != ids and other & ids
                   and not (len(other) > 1 and other < ids and claims[other].isdisjoint(claims[ids]))
                   for other in claims))


def _covered_end(block, carriers, slot):
    axis = _AXIS[block['ridge']]
    across = 1 - axis
    rect = block['rect']
    edge = rect[axis + 2 * slot]
    width = rect[across + 2] - rect[across]
    return any(
        other['id'] not in block['members'] and other['plate'] > block['plate']
        and abs(other['rect'][axis + 2 * (1 - slot)] - edge) <= .5
        and min(other['rect'][across + 2], rect[across + 2]) - max(other['rect'][across], rect[across]) >= .8 * width
        for other in carriers)


def _drawn_form(member):
    return member.get('plan_form_evidence', True)


def _measure_single(block, views, messages, notes):
    if _drawn_form(block) or block.get('protected') or block.get('plan_gambrel'):
        return _measure(block, views, messages, notes)
    # Try the drawn geometry first. A clear end on another axis (or behind
    # an estimated shed line) can replace the drawing's guessed form.
    primary = _direction(block)
    profiles = [block]
    if not block.get('low_side') or block.get('guessed_shed'):
        centred = {key: value for key, value in block.items() if key != 'low_side'}
        if block.get('low_side'):
            profiles.append({**centred, 'ridge': primary})
        profiles.append({**centred, 'ridge': 'yx'[_AXIS[primary]]})
    best = None
    for profile in profiles:
        trial_messages, trial_notes = [], []
        trial_views = [(camera, mark, number, {}) for camera, mark, number, _ in views]
        item = _measure(profile, trial_views, trial_messages, trial_notes)
        if profile is not block and block.get('guessed_shed') and not _gable_evidence(item, trial_views):
            continue
        if best is None or (item and (item['ends'] or not best[0])):
            best = item, trial_messages, trial_notes, trial_views
        if item and item['ends']:
            break
    item, trial_messages, trial_notes, trial_views = best
    messages.extend(trial_messages)
    notes.extend(trial_notes)
    for view, trial in zip(views, trial_views):
        view[3].update(trial[3])
    return item


def _gable_evidence(item, views):
    return item and (len(item['eaves']) == 2 or any(view[3].get('usable_peak') for view in views))


def _partial_span_conflict(ids, block, observed, views):
    # Test the partial marks on the shared ridge plane. The smaller claim
    # describes visibility, so it does not move the centre of that roof.
    for other, partial_views in views.items():
        if not (1 < len(other) and other < ids):
            continue
        for camera, mark, number, _ in partial_views:
            trial = [(camera, mark, number, {})]
            measured = _measure(block, trial, [], [], check_pitch=False)
            if measured and abs(measured['height'] - observed['height']) > math.hypot(
                    measured['error'], observed['error']):
                return True
            if not measured:
                alternate = {**block, 'ridge': 'yx'[_AXIS[block['ridge']]]}
                if _measure(alternate, trial, [], [], check_pitch=False):
                    return True
    return False


def _drawings_conflict(block, members, measured=None):
    explicit_pitches = set()
    outer_ends = defaultdict(set)
    for member in members:
        if member.get('protected') or member.get('plan_gambrel'):
            return True
        if 'plan_pitch' in member:
            explicit_pitches.add(member['plan_pitch'])
            explicit_pitches.update(member.get('plan_pitches', {}).values())
        if not _drawn_form(member):
            continue
        if member.get('plan_kind') in ('flat', 'shed'):
            return True
        if (member.get('plan_kind') in ('gable', 'hip') and member.get('plan_ridge')
                and member['plan_ridge'] != block['ridge']):
            return True
        axis = _AXIS[block['ridge']]
        for slot in (0, 1):
            end = block['ridge'] + str(slot)
            style = member.get('plan_ends', {}).get(end)
            if style and abs(member['rect'][axis + 2 * slot] - block['rect'][axis + 2 * slot]) <= 1.5:
                outer_ends[end].add(style)
    if any(len(styles) > 1 for styles in outer_ends.values()):
        return True
    return measured is not None and (
        any(abs(value - measured['pitch']) > measured['pitch_error'] for value in explicit_pitches)
        or explicit_pitches and max(explicit_pitches) - min(explicit_pitches) > measured['pitch_error']
        or any(end in measured['ends'] and measured['ends'][end] not in styles
               for end, styles in outer_ends.items()))


def recommendations(context, reply, *, photo_sizes, photo_numbers, extra_openings=None, check_live=None):
    """Return JSON decisions and camera diagnostics, with porch marks keyed by photo index."""
    result = {'version': ROOF_CONTRACT, 'blocks': {}, 'merges': [], 'flags': [], 'notes': [],
              'contrary_spans': [], 'unmeasured_spans': [], 'span_heights': [], 'breaks': []}
    blocks = {b['id']: b for b in context['blocks']}
    refs = {r['id']: r for r in context['openings']}
    unsupported = {(item['photo'], item['block']) for item in reply.get('unsupported', [])}
    diagnostics = [{'photo': photo_numbers[item['photo']], 'block': item['block'], 'skipped': item['reason']}
                   for item in reply.get('unsupported', [])]
    views, claims, messages = defaultdict(list), defaultdict(set), defaultdict(list)
    breaks, contrary_spans = set(), set()
    for photo in reply['photos']:
        if check_live:
            check_live()
        index = photo['photo']
        number = photo_numbers[index]
        marked_breaks = {frozenset(pair) for pair in photo.get('breaks', [])}
        # A marked break vetoes a new shared claim. Overriding a saved roof
        # requires the photo to register to the house first.
        breaks.update(marked_breaks)
        marks = {}
        for mark in photo.get('roofs', []):
            ids = frozenset(mark['blocks'])
            if ids and ids <= blocks.keys() and not any((index, key) in unsupported for key in ids):
                claims[ids].add(index)
                # A repeated row has the same camera and cannot increase
                # evidence for this span. Keep the best specified row.
                rank = (bool(mark.get('ridge')), bool(mark.get('peak')), len(mark.get('eaves', [])))
                if ids not in marks or rank > marks[ids][0]:
                    marks[ids] = rank, mark
        if not marks and not marked_breaks:
            continue
        diag = {'photo': number, 'roofs': []}
        diagnostics.append(diag)
        try:
            camera = _roof_camera(refs, (extra_openings or {}).get(index, []), photo['openings'],
                                  photo_sizes[index], context['ground'])
        except (ValueError, np.linalg.LinAlgError) as exc:
            diag['skipped'] = str(exc)
            continue
        contrary_spans.update(marked_breaks)
        diag.update(used=camera.used, rejected=camera.rejected, residual_px=camera.residual,
                    opening_errors_px=camera.opening_errors, camera=camera.params.tolist())
        for ids, (_, mark) in marks.items():
            mark_diag = {'blocks': sorted(ids)}
            diag['roofs'].append(mark_diag)
            views[ids].append((camera, mark, number, mark_diag))
    if check_live:
        check_live()

    merged, merged_spans, unmeasured = set(), [], []
    unclear = 'the photos do not clearly show one roof here'
    shared = 'the photos show one slope across these blocks'
    for ids in sorted(claims, key=lambda ids: (-len(ids), sorted(ids))):
        if len(ids) < 2 or any(ids < span for span in merged_spans):
            continue
        members = [b for key, b in blocks.items() if key in ids]
        largest = max(members, key=lambda b: _area(b['rect']))
        carriers = list(blocks.values())
        block = span_block(members, carriers)
        if not block and not largest.get('plan_form_evidence', True):
            block = span_block(members, carriers, ridge='yx'[_AXIS[_direction(largest)]])
        issues = messages[largest['id']]
        if (not block or ids & merged or len({b['plate'] for b in members}) < 2
                or _span_conflict(ids, claims, breaks)):
            issues.append(unclear)
            continue
        axis = _AXIS[block['ridge']]
        block = {**block, 'plan_ends': {end: style for member in members
                 if _drawn_form(member)
                 for end, style in member.get('plan_ends', {}).items()
                 if end.startswith(block['ridge'])
                 and abs(member['rect'][axis + 2 * int(end[1])] - block['rect'][axis + 2 * int(end[1])]) <= 1.5}}
        rake_ends = set()
        measure_issues, remarks = [], set()
        observed = _measure(block, views[ids], measure_issues, result['notes'], rake_ends=rake_ends, remarks=remarks)
        issues.extend(measure_issues)
        heights = [{k: diag[k] for k in ('ridge', 'eaves') if k in diag} for _, _, _, diag in views[ids]]
        result['span_heights'].extend({'members': sorted(ids), 'axis': block['ridge'], **h}
                                      for h in heights if h)
        # An eave remark is no reason to refuse: contradicts_span tests that height below.
        if len(claims[ids]) >= 2 and (not views[ids] or not observed
                and set(measure_issues) - remarks == {MEASUREMENT_TOO_UNCERTAIN}) and not _drawings_conflict(block, members):
            unmeasured.append(block)
            continue
        upper_plate = min(b['plate'] for b in members if b['plate'] > block['plate'])
        if not observed or not any(
                abs(_eave_offset(e['height'], block['plate'], observed['pitch'])) + e['error']
                < abs(_eave_offset(e['height'], upper_plate, observed['pitch']))
                for e in observed['eaves'].values()):
            issues.append(UNRESOLVED_SPAN)
            continue
        if _partial_span_conflict(ids, block, observed, views):
            contrary_spans.add(ids)
            issues.append('a partial view disagrees with the shared ridge')
            continue
        if _drawings_conflict(block, members, observed):
            issues.append('a drawn roof or a roof you edited conflicts with the shared slope')
            continue
        if any(b.get('guessed_shed') for b in members) and not _gable_evidence(observed, views[ids]):
            issues.append('the photos do not rule out separate shed roofs')
            continue
        # Allow for a hip unless the end meets a higher wall or its form is known.
        # An off-centre ridge can project past just one end of the union. For
        # clearance, accept a projected gable if both measured ends are gables.
        ends = {}
        for i in (0, 1):
            end = block['ridge'] + str(i)
            ends[end] = 'gable' if end not in observed['ends'] and _covered_end(block, carriers, i) else 'hip'
        ends.update(block['plan_ends'])
        two_gables = len(observed['ends']) == 2 and all(style == 'gable' for style in observed['ends'].values())
        ends.update({end: style for end, style in observed['ends'].items() if two_gables or end not in rake_ends})
        run = (block['rect'][3 - axis] - block['rect'][1 - axis]) / 2
        raw_pitch = 12 * (observed['height'] - block['plate']) / run
        pitch = min(raw_pitch, observed['pitch']) - observed['pitch_error']
        section = {**block, 'kind': 'gable', 'ends': ends, 'pitch': pitch}
        if pitch <= 0 or not clears_upper_floor(section, members, context['floors']):
            issues.append('the measured slope does not reliably clear the upper floor')
            continue
        merged.update(ids)
        merged_spans.append(ids)
        result['merges'].append({key: block[key] for key in ('id', 'rect', 'level', 'storey', 'plate', 'ridge', 'members')})
        result['blocks'][block['id']] = observed
        issues.append(shared)
        for form in ('shed', 'flat'):
            if any(b.get('plan_kind') == form and not _drawn_form(b) for b in members):
                issues.append(f'the shared roof replaces a guessed {form} roof')

    for key, block in blocks.items():
        ids = frozenset((key,))
        if key in merged or ids not in claims or block.get('plan_kind') == 'flat' and _drawn_form(block):
            continue
        if not views[ids]:
            messages[key].append('the drawings and photos did not agree on enough opening marks')
            continue
        if item := _measure_single(block, views[ids], messages[key], result['notes']):
            result['blocks'][key] = item
            contrary_spans.add(ids)
        for _, _, _, diag in views[ids]:
            heights = {k: diag[k] for k in ('ridge', 'eaves') if k in diag}
            if heights:
                result['span_heights'].append({'members': [key], 'axis': _direction(block), **heights})

    result['breaks'] = sorted(sorted(pair) for pair in breaks)
    for block in unmeasured:
        ids = set(block['members'])
        members = [blocks[key] for key in block['members']]
        largest = max(members, key=lambda b: _area(b['rect']))
        if ids & merged or any(other <= ids for other in contrary_spans):
            messages[largest['id']].append(UNRESOLVED_SPAN)
            continue
        # A permitted partial claim can still carry a measured height. A
        # ridge or eave at that height must not imply another roof.
        if contradicts_span(block, members, result, context['floors']):
            messages[largest['id']].append(UNRESOLVED_SPAN)
            continue
        result['unmeasured_spans'].append(block)

    for key, issues in messages.items():
        issues = list(dict.fromkeys(issue for issue in issues if issue != unclear or shared not in issues))
        if issues:
            place = _place(blocks[key], list(blocks.values())).lower()
            sentences = [f'For {place}, {issues[0]}.']
            sentences.extend(f'{line.capitalize()}.' for line in issues[1:])
            result['flags'].append({'block': key, 'text': ' '.join(sentences)})
    result['contrary_spans'] = sorted(sorted(ids) for ids in contrary_spans)
    return result, diagnostics


def unresolved_spans(measurements, original, selected):
    """Retain the photo review line when a candidate fails the build's geometry checks."""
    flags = []
    for span in measurements.get('unmeasured_spans', []):
        ids = set(span['members'])
        largest = max((b for b in original if b['id'] in ids), key=lambda b: _area(b['rect']), default=None)
        if largest is None or any(ids == set(b.get('members', ())) for b in selected):
            continue
        carrier = next((b for b in selected if largest['id'] == b['id']
                        or largest['id'] in b.get('members', ())), None)
        if carrier is not None:
            place = _place(carrier, selected).lower()
            flags.append({'block': carrier['id'], 'text': f'For {place}, {UNRESOLVED_SPAN}.'})
    return flags


def contradicts_span(span, members, measurements, floors, *, section=None):
    """Test calibrated heights independently of whether both ridge and eave resolved."""
    ids = set(span['members'])
    upper = [b for b in members if b['level'] != span['level']]
    for mark in measurements.get('span_heights', []):
        marked = set(mark['members'])
        if not marked <= ids:
            continue
        pitch = section['pitch'] if section else max(b.get('pitch', 8) for b in members)
        for eave in mark.get('eaves', {}).values():
            offset = abs(_eave_offset(eave['height'], span['plate'], pitch))
            if any(b['id'] in marked
                   and abs(_eave_offset(eave['height'], b['plate'], pitch)) + eave['error'] < offset
                   for b in upper):
                return True
        if ridge := mark.get('ridge'):
            high = ridge['height'] + ridge['error']
            if any(b['id'] in marked and high < floors.get(b['level'], -math.inf) + 4 - pitch / 12
                   for b in upper):
                return True
            if section and marked == ids and mark['axis'] == section['ridge']:
                if abs(section_ridge(section)[1] - ridge['height']) > ridge['error']:
                    return True
    return False
