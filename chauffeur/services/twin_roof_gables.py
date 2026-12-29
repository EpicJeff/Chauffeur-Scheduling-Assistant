"""Gable-edge crops and metrology, in memory only.

Image points are pixels; world distances and the target planes are building feet.
Camera parameters use the facade solver's focal-in-pixels representation.
"""
import base64
from collections import defaultdict
from io import BytesIO
import json
import math

import numpy as np
from PIL import Image

from services.twin_photo_metrology import _axes, weighted_estimate
from services.twin_model_supports import is_supported

GABLE_CONTRACT = 1
MARK_ERROR = 1.5  # Photo pixels per mark.
MAX_CROPS = 12
MAX_GAP = 2.  # Views further apart than this do not describe one pitch.
_SIDES = {'x0': 'left', 'x1': 'right', 'y0': 'front', 'y1': 'rear'}
_UNCERTAIN = 'The photo measurement is too uncertain.'


def _array(value, shape):
    try:
        value = np.asarray(value, dtype=float)
        return value if value.shape == shape and np.isfinite(value).all() else None
    except (ValueError, TypeError, OverflowError):
        return None


def _key(row):
    return json.dumps(row, sort_keys=True, default=str)


def find_crops(photos, fragment, usable=None):
    """Make at most twelve enlarged JPEG crops without reading or writing files."""
    candidates = []
    grouped = defaultdict(list)
    for row in (fragment or {}).get('photos', []):
        if isinstance(row, dict) and type(row.get('photo')) is int:
            grouped[row['photo']].extend(row.get('gables', []))
    for index in sorted(grouped):
        if (usable is not None and index not in usable) or not 0 <= index < len(photos):
            continue
        try:
            with Image.open(BytesIO(base64.b64decode(photos[index]['b64'], validate=True))) as source:
                raw = source.convert('RGB')
        except (KeyError, TypeError, ValueError, OSError, Image.DecompressionBombError):
            continue
        marks = []
        for mark in grouped[index]:
            if not isinstance(mark, dict) or not isinstance(mark.get('low'), (list, tuple)):
                continue
            peak = _array(mark.get('peak'), (2,))
            lows = [_array(p, (2,)) for p in mark.get('low', []) if p is not None]
            if peak is None or not lows or any(p is None for p in lows):
                continue
            pts = np.array([peak, *lows])
            if (np.any(pts < 0) or np.any(pts[:, 0] >= raw.width) or np.any(pts[:, 1] >= raw.height)
                    or mark.get('side') not in _SIDES.values()):
                continue
            if len(lows) == 1:
                mirrored = [2*peak[0]-lows[0][0], lows[0][1]]
                pts = np.array([peak, lows[0], mirrored])
            low, high = pts.min(0), pts.max(0)
            rank = float(np.prod(np.maximum(1, high-low)))
            marks.append((rank, mark, low, high))
        kept = []
        for rank, mark, low, high in sorted(marks, key=lambda r: (-r[0], _key(r[1]))):
            if any(mark['side'] == other['side'] and
                   np.linalg.norm(np.array(mark['peak'])-other['peak']) < .03*raw.width for other in kept):
                continue
            kept.append(mark)
            margin = max(80., .45*float(max(high-low)))
            if sum(p is not None for p in mark['low']) == 1:
                margin *= 2  # The unmarked edge often runs further than the marked one.
            box = [max(0, math.floor(low[0]-margin)), max(0, math.floor(low[1]-margin)),
                   min(raw.width, math.ceil(high[0]+margin)), min(raw.height, math.ceil(high[1]+margin))]
            image = raw.crop(box)
            scale = 1100/max(image.size)
            size = [max(1, round(image.width*scale)), max(1, round(image.height*scale))]
            image = image.resize(size, Image.Resampling.LANCZOS)
            buffer = BytesIO()
            image.save(buffer, 'JPEG', quality=90)
            item = {'photo': index, 'side': mark['side'], 'main': mark.get('main', False),
                    'peak': list(mark['peak']), 'box': box, 'scale': scale, 'size': size,
                    'image': {'mime': 'image/jpeg', 'b64': base64.b64encode(buffer.getvalue()).decode('ascii')}}
            # A hint is carried for tie-breaking only, never used to select a plane.
            if mark.get('block') is not None:
                item['block'] = mark['block']
            candidates.append((rank, item))
        raw.close()
    ranked = sorted(candidates, key=lambda r: (-r[0], r[1]['photo'], r[1]['side'], r[1]['peak']))
    selected, groups, seen = [], set(), set()
    def choose(row):
        if len(selected) < MAX_CROPS and not any(row is c for c in selected):
            selected.append(row)
            seen.add(row[1]['photo'])
    for row in ranked:
        item = row[1]
        # A hint only spreads the choice. Marks without one wait for the photo and main passes.
        if item['main'] is not True or 'block' not in item:
            continue
        group = (_key(item['block']), item['side'])
        if group not in groups:
            choose(row)
            groups.add(group)
    for row in ranked:
        if row[1]['photo'] not in seen:
            choose(row)
    for row in ranked:
        if row[1]['main'] is True:
            choose(row)
    for row in ranked:
        choose(row)
    return [row[1] for row in sorted(selected, key=lambda r: (r[1]['photo'], r[1]['side'], r[1]['peak']))]


def trace_context(crops):
    """Context for the crop-only read; no private world coordinates are needed."""
    return [{'crop': i, 'size': list(c['size']), 'faces': c['side'],
             'peak_near': [(c['peak'][j]-c['box'][j])*c['scale'] for j in (0, 1)]}
            for i, c in enumerate(crops)]


def _straight_edge(edge, scale=1.):
    if not isinstance(edge, (list, tuple)) or len(edge) not in (2, 3):
        return None
    points = _array(edge, (len(edge), 2))
    if points is None or np.linalg.norm(points[-1]-points[0]) < 1e-8:
        return None
    if len(points) == 3:
        line = points[2]-points[0]
        cross = line[0]*(points[1, 1]-points[0, 1])-line[1]*(points[1, 0]-points[0, 0])
        if abs(cross)/np.linalg.norm(line) > max(3, 2*MARK_ERROR*math.sqrt(1.5)*scale):
            points = points[:2]
    return points[[0, -1]]


def trace_edges(crops, fragment):
    """Map crop marks back to photo pixels, discarding a bent lower segment."""
    result, seen = [], set()
    for row in sorted((fragment or {}).get('gables', []), key=_key):
        index = row.get('crop') if isinstance(row, dict) else None
        if type(index) is not int or not 0 <= index < len(crops) or index in seen:
            continue
        seen.add(index)
        crop = crops[index]
        scale = crop['scale']
        if not math.isfinite(scale) or scale <= 0:
            continue
        def back(point):
            return (np.array(point)/scale+crop['box'][:2]).tolist()
        peak = _array(row.get('peak'), (2,))
        edges = [_straight_edge(row.get(side), scale) for side in ('left', 'right')]
        item = {'photo': crop['photo'], 'side': crop['side'], 'main': crop['main'],
                'sure': row.get('sure') is True, 'peak': back(peak) if peak is not None else None,
                'edges': [[back(p) for p in e] if e is not None else None for e in edges]}
        if crop.get('block') is not None:
            item['block'] = crop['block']
        result.append(item)
    return sorted(result, key=_key)


def camera(facade_photo=None, roof_camera=None):
    """Prefer a used facade fit; convert roof focal fraction and covariance."""
    if isinstance(facade_photo, dict) and facade_photo.get('used') is True:
        params = _array(facade_photo.get('camera'), (9,))
        if params is not None and params[0] > 0:
            return {'params': params.tolist(), 'sd': [0., .5, .5, .5, .01, .01, .01, 0., 0.],
                    'source': 'facade'}
    if roof_camera is None:
        return None
    try:
        params = _array(roof_camera.params, (7,))
        size = _array(roof_camera.size, (2,))
        covariance = _array(roof_camera.covariance, (7, 7))
        if (params is None or size is None or covariance is None or np.any(size <= 0)
                or params[0] <= 0 or np.any(np.diag(covariance) < 0)):
            return None
        sd = np.sqrt(np.diag(covariance)); sd[0] *= size[0]
        converted = np.r_[params[0]*size[0], params[1:], size/2]
        return {'params': converted.tolist(), 'sd': np.r_[sd, 0., 0.].tolist(), 'source': 'roof'}
    except (AttributeError, TypeError, ValueError, OverflowError):
        return None


def _overhang(section, end):
    # The house model lists its edges front, right, rear, left.
    edges = section.get('edges')
    edge = edges[('y0', 'x1', 'y1', 'x0').index(end)] if isinstance(edges, list) and len(edges) == 4 else None
    value = edge.get('overhang_ft') if isinstance(edge, dict) else None
    return float(section.get('overhang', 0) if value is None else value)


def targets(sections, blocks=()):
    """Vertical end planes, plus alternate ridge planes for a guessed form."""
    sections = list(sections or [])
    by_id = {s['id']: s for s in sections if isinstance(s, dict) and isinstance(s.get('id'), str)}
    by_block = {b['id']: b for b in blocks or [] if isinstance(b, dict) and isinstance(b.get('id'), str)}
    result = []
    for section in sorted(sections, key=_key):
        if (not isinstance(section, dict) or not isinstance(section.get('id'), str)
                or section.get('ghost') or section.get('state') == 'ghost'
                or section.get('kind') not in ('gable', 'hip') or section.get('gambrel')
                or is_supported(section) or isinstance(section.get('support'), str) or section.get('supports')):
            continue
        rect = _array(section.get('rect'), (4,))
        if rect is None or np.any(rect[2:] <= rect[:2]):
            continue
        ridge = section.get('ridge', 'x')
        if ridge not in ('x', 'y'):
            continue
        block_id = section.get('block_id')
        block = (by_block.get(block_id) if isinstance(block_id, str) else None)
        block = block or by_block.get(section['id'].removeprefix('roof-')) or {}
        guessed = section.get('plan_form_evidence', block.get('plan_form_evidence', True)) is False
        ends = [ridge+'0', ridge+'1']
        if section.get('dormer_of'):
            parent_ref = section['dormer_of']
            parent = by_id.get(parent_ref) if isinstance(parent_ref, str) else {'rect': parent_ref}
            if parent and _array(parent.get('rect'), (4,)) is not None:
                axis = 'xy'.index(ridge)
                centre = (parent['rect'][axis]+parent['rect'][axis+2])/2
                ends = [min(ends, key=lambda e: (-abs(rect[axis+2*int(e[1])]-centre), e))]
        elif guessed:
            other = 'y' if ridge == 'x' else 'x'
            ends.extend((other+'0', other+'1'))
        for end in ends:
            axis, slot = 'xy'.index(end[0]), int(end[1]); across = 1-axis
            try:
                at = rect[axis+2*slot] + (1 if slot else -1)*_overhang(section, end)
                plate = float(section['plate'])
            except (KeyError, TypeError, ValueError, OverflowError):
                continue
            if not math.isfinite(at) or not math.isfinite(plate):
                continue
            row = {'section': section['id'], 'end': end, 'side': _SIDES[end], 'axis': axis,
                   'at': float(at), 'span': [float(rect[across]), float(rect[across+2])],
                   'plate': plate, 'turns_ridge': end[0] != ridge, 'main': not bool(section.get('dormer_of'))}
            if block.get('id'):
                row['block'] = block['id']
            result.append(row)
    return sorted(result, key=_key)


def _hits(params, points, axis, at):
    """Batch ray/plane intersections for central-difference propagation."""
    fw, right, up = _axes(params[..., :7])
    rays = (fw[..., None, :] + right[..., None, :]*(points[..., 0]-params[..., 7, None])[..., None]/params[..., 0, None, None]
            - up[..., None, :]*(points[..., 1]-params[..., 8, None])[..., None]/params[..., 0, None, None])
    denominator = rays[..., axis]
    if np.any(np.abs(denominator) < 1e-8):
        raise ValueError('The wall is seen too much from the side.')
    distance = (np.asarray(at)-params[..., axis+1])[..., None]/denominator
    if np.any(distance <= 0):
        raise ValueError('The marked edge is behind the camera.')
    hits = params[..., None, 1:4]+distance[..., None]*rays
    if not np.isfinite(hits).all():
        raise ValueError(_UNCERTAIN)
    return hits


def _slopes(world, axis):
    across = 1-axis
    run = np.abs(world[..., 0, across]-world[..., 1, across])
    if np.any(run < 1e-7):
        raise ValueError(_UNCERTAIN)
    return 12*(world[..., 0, 2]-world[..., 1, 2])/run


def _pitch_error(params, sd, edges, target):
    points = np.array(edges).reshape(-1, 2)
    values = np.r_[params, target['at'], points.ravel()]
    steps = np.r_[.01, [.001]*3, [.00001]*3, [.01]*2, .001, np.full(points.size, .1)]
    changes = np.diag(steps)
    batch = np.concatenate([values[None, :], values+changes, values-changes])
    world = _hits(batch[:, :9], batch[:, 10:].reshape(len(batch), -1, 2), target['axis'], batch[:, 9])
    slopes = _slopes(world.reshape(len(batch), len(edges), 2, 3), target['axis'])
    if np.any(np.abs(slopes) < 1e-8):
        raise ValueError(_UNCERTAIN)
    pitches = len(edges)/np.sum(1/slopes, axis=-1)
    gradient = (pitches[1:len(values)+1]-pitches[len(values)+1:])/(2*steps)
    uncertainty = np.r_[sd, .5, np.full(points.size, MARK_ERROR)]
    propagated = float(np.linalg.norm(gradient*uncertainty))
    spread = abs(slopes[0, 0]-slopes[0, 1])/4 if len(edges) == 2 else 0.
    return float(pitches[0]), math.hypot(propagated, spread), slopes[0]


def _candidate(trace, params, target):
    axis = target['axis']; across = 1-axis
    sign = 1 if target['end'][1] == '1' else -1
    if trace.get('side') != target['side'] or (params[axis+1]-target['at'])*sign <= 0:
        return None
    lo, hi = target['span']; width = hi-lo
    if width <= 0:
        return None
    raw_edges = trace.get('edges', [])
    if not isinstance(raw_edges, (list, tuple)) or len(raw_edges) != 2:
        raise ValueError(_UNCERTAIN)
    edges = []
    for edge in raw_edges:
        if edge is None:
            continue
        pts = _array(edge, (len(edge), 2)) if isinstance(edge, (list, tuple)) and len(edge) in (2, 3) else None
        if pts is None:
            raise ValueError(_UNCERTAIN)
        edges.append(pts[[0, -1]])
    if not edges:
        return None
    world = [_hits(params, e, axis, target['at']) for e in edges]
    peak = trace.get('peak')
    if peak is not None:
        peak = _array(peak, (2,))
        if peak is None:
            raise ValueError(_UNCERTAIN)
        peak = _hits(params, peak[None, :], axis, target['at'])[0]
    elif len(world) == 2:
        a, b = world
        da, db = a[1]-a[0], b[1]-b[0]
        matrix = np.array([[da[across], -db[across]], [da[2], -db[2]]])
        if abs(np.linalg.det(matrix)) < 1e-8:
            return None
        t = np.linalg.solve(matrix, (b[0]-a[0])[[across, 2]])[0]
        peak = a[0]+da*t
    else:
        return None
    off = abs(peak[across]-(lo+hi)/2)
    if off > 1.5+.1*width:
        return None
    corner_errors, feet = [], []
    for edge in world:
        along = edge[:, across]
        if along.min() < lo-(3+.05*width) or along.max() > hi+(3+.05*width):
            return None
        run = edge[1, across]-edge[0, across]
        if abs(run) < 1e-7:
            return None
        corner = lo if edge.mean(0)[across] < peak[across] else hi
        z = edge[0, 2]+(corner-edge[0, across])*(edge[1, 2]-edge[0, 2])/run
        corner_errors.append(z-target['plate'])
        feet.append((corner, edge[1, across]))
    if len(feet) == 2 and len({corner for corner, _ in feet}) != 2:
        return None
    # A small camera turn raises one side of a wide gable and lowers the other.
    # Their mean cancels it, as the pitch does; each side alone gets that room.
    mean = sum(corner_errors)/len(corner_errors)
    room = .05*width if len(corner_errors) == 2 else 0.
    if not -2 <= mean <= 3.5 or any(not -2-room <= z <= 3.5+room for z in corner_errors):
        return None
    ray = peak[:2]-params[1:3]
    angle = math.asin(min(1., abs(ray[axis])/max(1e-8, float(np.linalg.norm(ray)))))
    full = len(feet) == 2 and {corner for corner, _ in feet} == {lo, hi} and all(abs(a-b) <= 2.5 for a, b in feet)
    return {'target': target, 'edges': edges, 'angle': angle, 'full': full,
            'score': off*.5+sum(map(abs, corner_errors))/len(corner_errors)}


def measure(traces, cameras, targets):
    """Match traces geometrically, propagate uncertainty, and combine agreeing views."""
    output = {'pitches': {}, 'flags': [], 'diagnostics': []}
    measured = defaultdict(list)
    refused = set()
    targets = [t for t in targets or [] if isinstance(t, dict) and isinstance(t.get('section'), str)
               and isinstance(t.get('end'), str) and t['end'] in _SIDES
               and t.get('side') in _SIDES.values() and type(t.get('axis')) is int and t['axis'] in (0, 1)
               and _array(t.get('span'), (2,)) is not None
               and _array([t.get('at'), t.get('plate')], (2,)) is not None]
    targets = sorted(targets, key=_key)

    def diagnostic(trace, text, section=None):
        row = {'photo': trace.get('photo'), 'text': text}
        if section is not None:
            row['section'] = section
            refused.add(section)
        output['diagnostics'].append(row)

    for trace in sorted(traces or [], key=_key):
        if not isinstance(trace, dict):
            continue
        photo = trace.get('photo')
        cam = cameras.get(photo, cameras.get(str(photo))) if isinstance(cameras, dict) else (
            cameras[photo] if type(photo) is int and cameras and 0 <= photo < len(cameras) else None)
        params = _array(cam.get('params'), (9,)) if isinstance(cam, dict) else None
        sd = _array(cam.get('sd'), (9,)) if isinstance(cam, dict) else None
        if params is None or sd is None or np.any(sd < 0) or params[0] <= 0:
            diagnostic(trace, 'The drawings and photos did not agree on enough opening marks.')
            continue
        candidates = []
        for target in targets:
            try:
                candidate = _candidate(trace, params, target)
            except (ValueError, TypeError, OverflowError, np.linalg.LinAlgError):
                candidate = None
            if candidate is not None:
                candidates.append(candidate)
        if not candidates:
            diagnostic(trace, 'The marked gable does not clearly match a roof end.')
            continue
        candidates.sort(key=lambda c: (c['score'], _key(c['target'])))
        best = candidates[0]
        near = [c for c in candidates if c['score'] <= best['score']+.35]
        if len({c['target']['section'] for c in near}) > 1:
            hinted = [c for c in near if trace.get('block') is not None and trace['block'] in
                      (c['target']['section'], c['target'].get('block'), str(c['target']['section']).removeprefix('roof-'))]
            if not hinted:
                hinted = [c for c in near if 'main' in c['target'] and trace.get('main') == c['target']['main']]
            if len({c['target']['section'] for c in hinted}) == 1:
                best = min(hinted, key=lambda c: (c['score'], _key(c['target'])))
            else:
                for section in sorted({c['target']['section'] for c in near}):
                    diagnostic(trace, 'The marked gable could belong to more than one roof.', section)
                continue
        target = best['target']; section = target['section']
        reason = None
        if trace.get('sure') is not True:
            reason = 'The photos do not clearly show the gable edges.'
        elif best['angle'] < math.radians(15):
            reason = 'The wall is seen too much from the side.'
        elif (target['turns_ridge'] or target.get('whole')) and not best['full']:
            reason = 'The photos do not clearly show the whole gable.'
        if reason:
            diagnostic(trace, reason, section)
            continue
        try:
            pitch, error, slopes = _pitch_error(params, sd, best['edges'], target)
            if not np.isfinite([pitch, error, *slopes]).all():
                reason = _UNCERTAIN
            elif len(slopes) == 2 and abs(slopes[0]-slopes[1]) > 3:
                reason = 'The two gable edges disagree.'
            elif np.any(slopes <= 0) or not 2.5 <= pitch <= 14.5:
                reason = 'The marked gable implies an impossible roof pitch.'
            elif error > 1.5:
                reason = _UNCERTAIN
        except (ValueError, TypeError, OverflowError, np.linalg.LinAlgError):
            reason = _UNCERTAIN
        if reason:
            diagnostic(trace, reason, section)
            continue
        measured[section].append({'pitch': pitch, 'error': error, 'end': target['end'],
                                  'ridge': target['end'][0], 'photo': photo, 'two': len(slopes) == 2})
    for section, rows in sorted(measured.items()):
        # Collapse duplicate marks: a crop repeated in the same photo is not independent evidence.
        unique = {}
        for row in sorted(rows, key=lambda r: (r['error'], _key(r))):
            unique.setdefault((row['photo'], row['end']), row)
        rows = list(unique.values())
        kept = [r for r in rows if r['two'] or any(
            (q['photo'] != r['photo'] or q['end'] != r['end']) and q['ridge'] == r['ridge']
            and abs(q['pitch']-r['pitch']) <= 1 for q in rows)]
        if not kept:
            diagnostic({'photo': rows[0]['photo']}, 'Only one gable edge could be measured.', section)
            continue
        gap = max(r['pitch'] for r in kept)-min(r['pitch'] for r in kept)
        if len({r['ridge'] for r in kept}) > 1 or gap > max(MAX_GAP, math.hypot(*(r['error'] for r in kept))):
            diagnostic({'photo': kept[0]['photo']}, 'The photos disagree about the roof pitch.', section)
            continue
        raw, error = weighted_estimate((r['pitch'], r['error']) for r in kept)
        # Views that differ by more than their errors still bound the pitch.
        error = max(error, gap/2)
        rounded = round(raw) if abs(raw-round(raw)) <= .35 else round(raw*2)/2
        output['pitches'][section] = {'pitch': max(3, min(14, rounded)), 'error': error,
                                      'ends': sorted({r['end'] for r in kept}),
                                      'photos': sorted({r['photo'] for r in kept}, key=str),
                                      'ridge': kept[0]['ridge'], 'raw': raw}
        if gap > 1 + 1e-6 and len({r['photo'] for r in kept}) > 1:
            output['flags'].append({'section': section, 'text':
                'Two photos show different slopes here. I used the middle. Check this roof.'})
    for section in sorted(refused-set(output['pitches'])):
        output['flags'].append({'section': section, 'text': _UNCERTAIN})
    output['diagnostics'] = sorted(output['diagnostics'], key=_key)
    return output


def spans(traces, cameras, blocks, *, overhang=1.):
    """Prove rectangular unions against the same competing single-block planes."""
    from services.twin_roof_photos import span_block
    from services.twin_roof_derive import _shared_edge

    blocks = sorted(blocks or [], key=lambda b: b['id'])
    if not traces or len(blocks) < 2:
        return []
    neighbours = {i: {j for j, other in enumerate(blocks) if i != j and
                     _shared_edge(block['rect'], other['rect'], gap_tolerance=1e-6)}
                  for i, block in enumerate(blocks)}
    frontier = {frozenset([i]) for i in range(len(blocks))}
    candidates = {}
    planes = []

    def add_planes(block, identity, ridge, whole=False):
        section = {**block, 'id': identity, 'kind': 'gable', 'ridge': ridge, 'overhang': overhang}
        planes.extend({**t, 'whole': whole} for t in targets([section]))

    for block in blocks:
        for ridge in ('x', 'y'):
            add_planes(block, 'single:'+_key([block['id'], ridge]), ridge)
    # Grow only connected sets; deduplicate at each size before geometry work.
    for size in range(2, 5):
        frontier = {group | {j} for group in frontier
                    for i in group for j in neighbours[i] if j not in group}
        for group in sorted(frontier, key=lambda ids: tuple(sorted(ids))):
            members = [blocks[i] for i in sorted(group)]
            for ridge in ('x', 'y'):
                block = span_block(members, blocks, ridge=ridge)
                if block is None:
                    continue
                identity = 'span:'+_key([block['members'], ridge])
                candidates[identity] = block
                add_planes(block, identity, ridge, whole=True)
    measured = measure(traces, cameras, planes)['pitches']
    proven = [{**block, **{k: measured[key][k] for k in ('pitch', 'error', 'ends', 'photos')}}
              for key, block in candidates.items() if key in measured]
    result, occupied = [], set()
    for block in sorted(proven, key=lambda b: (b['error'], b['id'], _key(b))):
        if not occupied.intersection(block['members']):
            result.append(block)
            occupied.update(block['members'])
    return result
