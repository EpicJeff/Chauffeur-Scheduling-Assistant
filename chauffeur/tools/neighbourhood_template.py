"""Compile a compact, attributed house trace into an ordinary template plan.

python tools/neighbourhood_template.py INPUT.trace.json OUTPUT.json [--house-exports DIR]
Coordinates in the trace are feet from its front-left origin. No network, store,
Library download, generated-house path or renderer-specific records are used.
"""
import argparse
from collections import Counter
from copy import deepcopy
import json
from math import ceil, hypot
from pathlib import Path
import re
from statistics import median
import subprocess
import sys
from uuid import NAMESPACE_URL, uuid5

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from services.twin_plan import normalize
from services.twin_roof_issues import _planes as roof_planes


DERIVED_OPENINGS_RULE = (
    'Derived by rule, not photographic evidence: use the most common front window '
    'unit (width, sill, head, split) on the same storey, excluding sidelights, '
    'transoms, garage/non-front windows and widths under 2 ft; otherwise use the '
    'house\'s most common eligible front unit, or a 3 ft by 4.5 ft unit if none '
    'exists. Ties use the narrower single. Units wider than 4 ft or with multiple '
    'panels count as pairs, eligible only on runs at least 14 ft at every fit. Reuse its '
    'width, sill, head, grille and trim, with singles by default (pairs only on runs '
    'at least 14 ft); centre the front rhythm on eligible exterior runs, round its '
    'spacing up to respect one opening per 10 ft, and stack matching storeys. Keep '
    '2 ft from corners and 1 ft from roof contacts, porch roofs/posts, other openings '
    'and every stretch line at all nine minimum/authored/maximum fits allowed '
    'by the template; record clearance '
    'exceptions. Add one 6 by 6 ft 8 in rear living-area slider, one '
    'storey window per exposed garage side/rear and one 3 ft non-street service door; '
    'shared walls stay blank. Mirror an evidenced gable vent only onto a matching '
    'gable end. Shutters stay on the evidenced front only. Every addition is '
    'flagged derived=rule here and explained in the ordinary plan why field.'
)


def axis_limit(template, axis):
    return 0 if axis in template.get("fixed_axes", []) else template.get("max_stretch", .25)


def stretch_value(value, zones, delta):
    """The runtime axis map, in the trace's source frame (legacy cuts too)."""
    if not zones:
        if delta != 0:
            raise ValueError("Nonzero delta on fixed or empty axis")
        return value
    if isinstance(zones[0], (list, tuple)):
        total = sum(b-a for a, b in zones)
        if delta <= -total+1e-6:
            raise ValueError('Elastic compression would collapse or invert a zone')
        return value + delta*sum(max(0, min(value, b)-a) for a, b in zones)/total-delta/2
    return value + sum(value > cut+1e-6 for cut in zones)*delta/len(zones)-delta/2


def is_dormer(section):
    return bool(section.get('dormer_of')) or 'dormer' in (section.get('roof_group') or section.get('id') or '')


def stretch_wall(wall, zones, delta):
    """Python twin of the runtime wall transform, retaining endpoint offsets."""
    def move(point):
        return [stretch_value(point[k], zones.get(axis, []), delta[k]) for k, axis in enumerate(('x', 'y'))]
    moved = deepcopy(wall)
    for key in ('from', 'to'):
        moved[key] = move(wall[key])
    if 'footprint' in wall:
        if any(v and isinstance(v[0], (list, tuple)) for v in zones.values()):
            moved['footprint'] = []
            for p in wall['footprint']:
                endpoint = min(('from', 'to'), key=lambda key: hypot(*(p[k]-wall[key][k] for k in (0, 1))))
                moved['footprint'].append([moved[endpoint][k]+p[k]-wall[endpoint][k] for k in (0, 1)])
        else:
            moved['footprint'] = [move(p) for p in wall['footprint']]
    return moved


def source_walls(trace):
    """Ordinary wall carriers in the trace's feet/source frame."""
    walls = []
    for loop in trace.get('wall_loops', trace['levels']):
        for i, start in enumerate(loop['outline']):
            wid = f'{loop["id"]}-w{i}'
            pieces = trace.get('wall_segments', {}).get(wid, [dict(
                **{'from': start}, to=loop['outline'][(i+1) % len(loop['outline'])], exterior=True)])
            for j, piece in enumerate(pieces):
                piece_id = wid if j == 0 else f'{wid}-{j}'
                walls.append(dict(id=piece_id,
                                  level=loop.get('level', loop['id']),
                                  height=trace.get('wall_heights', {}).get(piece_id,
                                      trace.get('wall_heights', {}).get(wid, loop.get('height', loop.get('ceiling')))),
                                  **deepcopy(piece)))
    return walls


def derive_openings(trace):
    """Derive repeatable side/rear records, without altering front evidence.

    Traces use a street-facing minimum-Y front. Garage loops are identified by
    sunken room floors or evidenced garage doors, never template-specific ids.
    Candidate placements must survive all nine fits before they are accepted;
    the runtime stretch and the renderer need no knowledge of this rule.
    """
    trace = deepcopy(trace)
    trace['derived_openings_rule'] = DERIVED_OPENINGS_RULE
    if 'elastic' in trace:
        trace['derived_openings_rule'] = DERIVED_OPENINGS_RULE.replace(
            'and every stretch line', 'at the re-spaced fixed-size apertures under the elastic map')
    openings = trace['openings'] = {w: [o for o in oo if o.get('derived') != 'rule']
                                   for w, oo in trace['openings'].items()}
    trace['gable_openings'] = [o for o in trace.get('gable_openings', []) if o.get('derived') != 'rule']
    trace['estimates'] = [e for e in trace.get('estimates', []) if not e.startswith('Derived opening ')]
    skipped = trace['derived_openings_skipped'] = {}
    walls = source_walls(trace)
    observed_blank = set(trace.get('observed_blank_fronts', []))
    omitted_windows = trace.get('omit_derived_windows', {})
    unused_omissions = set(omitted_windows)
    front_ids = {w['id'] for w in walls if w['exterior'] and w['from'][1] == w['to'][1]
                 and w['from'][0] < w['to'][0]}
    if observed_blank - front_ids or any(openings.get(wid) for wid in observed_blank):
        raise ValueError('Observed blank fronts must be exterior street-facing walls without openings.')
    for wid in sorted(observed_blank):
        skipped[wid] = 'Photo evidence: this street-facing wall is blank.'
    levels = {l['id']: l for l in trace['levels']}
    garage = {loop['id']: r['floor_offset_ft']
              for loop in trace.get('wall_loops', trace['levels'])
              for r in trace.get('rooms', [])
              if r.get('floor_offset_ft', 0) < 0 and r['polygon'] == loop['outline']}
    # A garage can share the main floor's grade. Its evidenced garage opening
    # identifies the loop just as reliably as a negative room floor offset.
    for wall, rows in openings.items():
        if any(o['kind'] == 'garage' for o in rows):
            garage.setdefault(wall.split('-w')[0], 0)
    is_garage = lambda w: w['id'].split('-w')[0] in garage
    floor = lambda w: garage.get(w['id'].split('-w')[0], 0) + levels[w['level']]['elevation']
    length = lambda w: hypot(w['to'][0]-w['from'][0], w['to'][1]-w['from'][1])
    wpoint = lambda w, at: [w['from'][k]+(w['to'][k]-w['from'][k])*at/length(w) for k in (0, 1)]
    width = max(p[0] for p in trace['footprint'])-min(p[0] for p in trace['footprint'])
    depth = max(p[1] for p in trace['footprint'])-min(p[1] for p in trace['footprint'])
    lx, ly = (axis_limit(trace, k) for k in ('x', 'y'))
    deltas = [(x*width, y*depth) for x in (0, -lx, lx) for y in (0, -ly, ly)]

    def move(p, delta):
        return [stretch_value(p[k], trace.get('elastic', trace.get('stretch')).get(axis, []), delta[k])
                for k, axis in enumerate(('x', 'y'))]

    profiles = {}

    def roof_profile(s, rect):
        key = (id(s), tuple(rect))
        if key not in profiles:
            profiles[key] = roof_planes({**s, 'rect': rect})
        return profiles[key]

    def roof_height(s, p, rect):
        x0, y0, x1, y1 = rect
        if not (x0-1e-7 <= p[0] <= x1+1e-7 and y0-1e-7 <= p[1] <= y1+1e-7):
            return None
        return min(a*p[0]+b*p[1]+c for a, b, c in roof_profile(s, rect))

    def fits(w, o):
        if o['at']-o['width']/2 < 2-1e-7 or o['at']+o['width']/2 > length(w)-2+1e-7:
            return False
        ends = [wpoint(w, o['at']+sign*o['width']/2) for sign in (-1, 1)]
        z = floor(w)
        for delta in deltas:
            moved_wall = stretch_wall(w, trace.get('elastic', trace.get('stretch')), delta)
            a, b = moved_wall['from'], moved_wall['to']
            span = hypot(b[0]-a[0], b[1]-a[1])
            if 'elastic' in trace:
                mid = move(wpoint(w, o['at']), delta)
                ep = [[mid[k]+sign*o['width']/2*(b[k]-a[k])/span for k in (0, 1)]
                      for sign in (-1, 1)]
            else:
                ep = [move(p, delta) for p in ends]
            along = [sum((p[k]-a[k])*(b[k]-a[k]) for k in (0, 1))/span for p in ep]
            if min(along) < 2-1e-7 or max(along) > span-2+1e-7:
                return False
            # A discrete feature is never stretched through a cut.
            for k, axis in ([] if 'elastic' in trace else enumerate(('x', 'y'))):
                for cut in trace['stretch'].get(axis, []):
                    line = move([cut if j == k else 0 for j in (0, 1)], delta)[k]
                    if not (max(p[k] for p in ep) <= line-1+1e-7 or min(p[k] for p in ep) >= line+1-1e-7):
                        return False
            for other in openings.get(w['id'], []):
                centre = move(wpoint(w, other['at']), delta)
                mid = move(wpoint(w, o['at']), delta)
                if hypot(mid[0]-centre[0], mid[1]-centre[1]) < (o['width']+other['width'])/2+1-1e-7:
                    return False
            if 'elastic' in trace:
                for chimney in trace.get('chimneys', []):
                    centre = move(chimney['at'], delta)
                    if all(min(p[k] for p in ep) < centre[k]+chimney['size_ft'][k]/2+1-1e-7 and
                           max(p[k] for p in ep) > centre[k]-chimney['size_ft'][k]/2-1+1e-7
                           for k in (0, 1)):
                        return False
            for s in trace['roof_sections']:
                rect = move(s['rect'][:2], delta)+move(s['rect'][2:], delta)
                key = s.get('roof_group') or s.get('id')
                if 'elastic' in trace and is_dormer(s):
                    group = [v for v in trace['roof_sections']
                             if (v.get('roof_group') or v.get('id')) == key] if key else [s]
                    centre = [(min(v['rect'][k] for v in group)+max(v['rect'][k+2] for v in group))/2 for k in (0, 1)]
                    moved = move(centre, delta)
                    rect = [v+moved[k % 2]-centre[k % 2] for k, v in enumerate(s['rect'])]
                # A ground-floor opening must be outside a porch roof's plan
                # projection as well as clear of its vertical roof contact.
                if s.get('porch') and w['level'] == trace['levels'][0]['id'] and not is_garage(w):
                    if not any(max(p[k] for p in ep) <= rect[k]-1+1e-7 or
                               min(p[k] for p in ep) >= rect[k+2]+1-1e-7 for k in (0, 1)):
                        return False
                # Sample the full aperture. Roof profiles here are piecewise
                # linear; include the ridge for an exact extremum as well.
                samples = [j/16 for j in range(17)]
                for k in (0, 1):
                    if abs(ep[1][k]-ep[0][k]) > 1e-7:
                        samples += [(v-ep[0][k])/(ep[1][k]-ep[0][k]) for v in
                                    (rect[k], (rect[k]+rect[k+2])/2, rect[k+2])]
                if s.get('pitches') or s.get('ends'):
                    run = [ep[1][k]-ep[0][k] for k in (0, 1)]
                    lines = [(a*run[0]+b*run[1], a*ep[0][0]+b*ep[0][1]+c)
                             for a, b, c in roof_profile(s, rect)]
                    for i, (slope, height) in enumerate(lines):
                        for other_slope, other_height in lines[:i]:
                            if abs(slope-other_slope) > 1e-7:
                                samples.append((other_height-height)/(slope-other_slope))
                for t in samples:
                    if not 0 <= t <= 1:
                        continue
                    p = [ep[0][k]+(ep[1][k]-ep[0][k])*t for k in (0, 1)]
                    h = roof_height(s, p, rect)
                    lower_level = levels[s['level']]['elevation'] < levels[w['level']]['elevation']
                    # Below a lower storey's roof is enclosed attic, even
                    # when that roof sits wholly above the opening's head.
                    if h is not None and h > z+o['sill']-1+1e-7 and (lower_level or h < z+o['head']+1-1e-7):
                        return False
            for porch in trace['porches']:
                for post in porch.get('columns', []):
                    p = move(post['at'], delta)
                    if all(min(q[k] for q in ep)-1-post['size']/2 < p[k] <
                           max(q[k] for q in ep)+1+post['size']/2 for k in (0, 1)):
                        return False
        return True

    def add(w, o, suffix):
        o = {**deepcopy(o), 'id': f'derived-{suffix}', 'derived': 'rule'}
        openings.setdefault(w['id'], []).append(o)
        trace['estimates'].append(f'Derived opening {o["id"]} on {w["id"]}: rule, not photo evidence.')

    def eligible(o, minimum):
        return (o['kind'] == 'window' and o['width'] >= minimum
                and not any(word in o['id'].lower() for word in ('sidelight', 'transom')))

    def common(rows):
        key = lambda o: (o['width'], o['sill'], o['head'], o.get('split'), o.get('panels', 1))
        counts = Counter(key(o) for _, o in rows)
        return min((o for _, o in rows), key=lambda o: (-counts[key(o)],
                   o['width'] > 4 or o.get('panels', 1) > 1, o['width'],
                   o['sill'], o['head'], o.get('split') or ''))

    house_windows = [(w, o) for w in walls for o in openings.get(w['id'], [])
                     if not is_garage(w) and w['from'][1] == w['to'][1]
                     and w['from'][0] < w['to'][0] and eligible(o, 2)]
    units, rhythms = {}, {}
    for level in levels:
        # Separate wall volumes at the same elevation belong to one storey.
        front = [(w, o) for w in walls
                 if levels[w['level']]['elevation'] == levels[level]['elevation']
                 and not is_garage(w) and w['from'][1] == w['to'][1]
                 and w['from'][0] < w['to'][0]
                 for o in openings.get(w['id'], []) if eligible(o, 2)]
        units[level] = front
        original = (common(front) if front else common(house_windows) if house_windows else
                    dict(kind='window', width=3, sill=3, head=7.5, panels=1))
        # Stacked panes belong to one frontage station. A zero interval
        # between the panes would collapse the side and rear spacing.
        gaps = []
        for wall in walls:
            positions = []
            for station in sorted(o['at'] for w, o in front if w['id'] == wall['id']):
                if not positions or station - positions[-1] > .01:
                    positions.append(station)
            gaps.extend(b - a for a, b in zip(positions, positions[1:]))
        rhythms[level] = median(gaps) if gaps else original['width']+1

    def unit(w):
        shortest = min(hypot(*(move(w['to'], d)[k]-move(w['from'], d)[k] for k in (0, 1)))
                       for d in deltas)
        allowed = lambda o: shortest >= 14-1e-7 or (o['width'] <= 4 and o.get('panels', 1) <= 1)
        front = [(v, o) for v, o in units[w['level']] if allowed(o)]
        house = [(v, o) for v, o in house_windows if allowed(o)]
        original = common(front or house) if front or house else dict(
            kind='window', width=3, sill=3, head=7.5, panels=1)
        return {k: deepcopy(v) for k, v in original.items()
                if k not in ('id', 'at', 'shutters', 'why', 'derived')}

    def candidates(w, target):
        return sorted([i/4 for i in range(ceil(length(w)*4)+1)], key=lambda x: (abs(x-target), x))

    # One service door on an exposed non-street garage wall, before placing
    # that wall's window, so both retain full corner and mutual clearances.
    garage_rears = [w for w in walls if is_garage(w) and w['exterior'] and
                    not (w['from'][1] == w['to'][1] and w['from'][0] < w['to'][0])
                    and not openings.get(w['id']) and length(w) >= 7]
    service = False
    for w in sorted(garage_rears, key=length):
        for at in candidates(w, 3.5):
            o = dict(kind='door', at=at, width=3, sill=0, head=7, panels=1)
            if not fits(w, o):
                continue
            openings.setdefault(w['id'], []).append(o)
            possible = any(fits(w, dict(unit(w), at=p)) for p in candidates(w, length(w)/2))
            openings[w['id']].pop()
            if possible:
                add(w, o, 'service-'+w['id']); service = True; break
        if service:
            break
    if garage and not service:
        skipped['service-door'] = 'No clear non-street garage wall for a service door; derived convenience opening omitted.'

    # Prefer the rear living wall. An alley wing can leave only a narrow
    # return there, in which case a side wall at that end can face the yard.
    body = [w for w in walls if not is_garage(w) and w['exterior']]
    ground = trace['levels'][0]['id']
    rear = max((w for w in body if w['level'] == ground and w['from'][0] > w['to'][0]
                and w['from'][1] == w['to'][1]), key=lambda w: (w['from'][1], length(w)))
    rear_y = rear['from'][1]
    yard_sides = [w for w in body if w['level'] == ground and w['from'][0] == w['to'][0]
                  and max(w['from'][1], w['to'][1]) == rear_y and not openings.get(w['id'])]
    patio = False
    for w in [rear, *sorted(yard_sides, key=length, reverse=True)]:
        target = length(w) / 3 if w == rear or w['from'][1] == rear_y else 2 * length(w) / 3
        for at in candidates(w, target):
            o = dict(kind='slider', at=at, width=6, sill=0, head=20/3, panels=2)
            if fits(w, o):
                add(w, o, 'patio-'+w['id'])
                patio = True
                break
        if patio:
            break
    if not patio:
        raise ValueError('No clear rear living-area wall for the patio slider')

    handled = set()
    for w in walls:
        if not w['exterior'] or w['id'] in observed_blank:
            continue
        if any(o.get('derived') != 'rule' for o in openings.get(w['id'], [])):
            continue  # Front evidence is immutable.
        if w['id'] in handled:
            continue
        if length(w) < 6:
            skipped[w['id']] = 'Clearance: run under 6 ft; cannot keep 2 ft corners and a front unit.'
            continue
        group = [w] + [v for v in body if v['id'] != w['id'] and v['level'] != w['level'] and
                        v['from'] == w['from'] and v['to'] == w['to'] and not openings.get(v['id'])
                        and v['id'] not in observed_blank]
        handled.update(v['id'] for v in group)
        min_length = min(hypot(*(move(w['to'], d)[k]-move(w['from'], d)[k] for k in (0, 1))) for d in deltas)
        count = 1 if is_garage(w) else max(1, int(min_length/10))-len(openings.get(w['id'], []))
        chosen = []
        for n in range(max(0, count), 0, -1):
            rhythm = rhythms[w['level']]
            spacing = ceil(10/rhythm)*rhythm
            for centre in candidates(w, length(w)/2):
                ats = [centre+(j-(n-1)/2)*spacing for j in range(n)]
                if all(fits(v, dict(unit(v), at=at))
                       for v in group for at in ats) and all(
                           hypot(*(move(wpoint(v, a), d)[k]-move(wpoint(v, b), d)[k] for k in (0, 1)))
                           >= unit(v)['width']+1-1e-7
                           for v in group for i, a in enumerate(ats) for b in ats[i+1:] for d in deltas):
                    chosen = ats; break
            if chosen:
                break
        for v in group:
            for i, at in enumerate(chosen):
                suffix = f'{v["id"]}-{i+1}'
                opening_id = f'derived-{suffix}'
                if opening_id in omitted_windows:
                    skipped[opening_id] = omitted_windows[opening_id]
                    unused_omissions.discard(opening_id)
                else:
                    add(v, dict(unit(v), at=at), suffix)
            if not chosen:
                mechanism = 'elastic zones/roof/porch' if 'elastic' in trace else 'stretch/roof/porch'
                skipped[v['id']] = (f'Clearance: no front unit fits 2 ft corners, 1 ft {mechanism} '
                                     f'clearance at all nine fits (shortest run {min_length:.2f} ft).')

    if unused_omissions:
        raise ValueError('Unused omit_derived_windows ids: ' + ', '.join(sorted(unused_omissions)))

    for vent in list(trace['gable_openings']):
        section = next(s for s in trace['roof_sections'] if s['id'] == vent['section'])
        opposite = 'rear' if vent['gable'] == 'front' else 'front'
        end = section['ridge']+('1' if opposite == 'rear' else '0')
        if section['kind'] == 'gable' and section.get('ends', {}).get(end, 'gable') == 'gable':
            o = {**deepcopy(vent), 'id': f'derived-{vent["id"]}-{opposite}', 'gable': opposite, 'derived': 'rule'}
            # A partition between adjacent roof runs is not an exposed gable.
            # Keep the complete aperture clear at every permitted fit, just as
            # for derived wall openings; never create a vent buried in a roof.
            across = 1 if section['ridge'] == 'x' else 0
            visible = True
            for delta in deltas:
                r = move(section['rect'][:2], delta) + move(section['rect'][2:], delta)
                centre = move([vent.get('x', 0), vent.get('y', 0)], delta)[across]
                for offset in (-vent['width']/2, 0, vent['width']/2):
                    p = [0, 0]
                    p[across] = centre + offset
                    p[1-across] = r[1-across+(2 if opposite == 'rear' else 0)]
                    for other in trace['roof_sections']:
                        if other is section:
                            continue
                        rect = move(other['rect'][:2], delta) + move(other['rect'][2:], delta)
                        if is_dormer(other):
                            old = [(other['rect'][k]+other['rect'][k+2])/2 for k in (0, 1)]
                            shift = [a-b for a, b in zip(move(old, delta), old)]
                            rect = [v+shift[k % 2] for k, v in enumerate(other['rect'])]
                        height = roof_height(other, p, rect)
                        if height is not None and height > section['plate']+vent['sill']-1+1e-7:
                            visible = False
            if not visible:
                skipped[o['id']] = 'No exposed matching gable end: aperture meets an adjacent roof at a permitted fit.'
                continue
            trace['gable_openings'].append(o)
            trace['estimates'].append(f'Derived opening {o["id"]}: mirrored evidenced gable unit by rule, not photo evidence.')
    return trace


def accent_finishes(trace, plan, street_slab=None):
    """Mark compiled plan refs by path so ordinary house exports keep their schema."""
    accents = trace.get('accents', [])
    if not isinstance(accents, list):
        raise ValueError('Trace accents must be a list of #rrggbb colours.')
    colours = set()
    for accent in accents:
        if not isinstance(accent, str) or not re.fullmatch(r'#[0-9a-fA-F]{6}', accent):
            raise ValueError(f'Invalid accent colour {accent!r}; expected #rrggbb.')
        colours.add(accent.lower())
    if not colours and street_slab is None:
        return []
    main = plan['buildings'][0]['materials'].get('siding', {}).get('color', '').lower()
    if main in colours:
        raise ValueError(f'Accent {main} equals the trace main siding colour.')

    paths, used = [], set()

    def mark(ref, path):
        colour = ref.get('color') if isinstance(ref, dict) else None
        if isinstance(colour, str) and colour.lower() in colours:
            paths.append(path)
            used.add(colour.lower())

    def walk(value, path):
        if isinstance(value, list):
            for index, item in enumerate(value):
                walk(item, [*path, index])
        elif isinstance(value, dict):
            for key, item in value.items():
                child = [*path, key]
                if key == 'material' or key.endswith('_material'):
                    mark(item, child)
                elif key in ('materials', 'faces', 'plane_materials') and isinstance(item, dict):
                    for slot, ref in item.items():
                        mark(ref, [*child, slot])
                walk(item, child)

    walk(plan, [])
    if street_slab is not None:
        if not isinstance(street_slab, dict) or street_slab.get('id') != 'painted_trim':
            raise ValueError('The street slab must use painted_trim and a listed accent colour.')
        colour = street_slab.get('color')
        if not isinstance(colour, str) or colour.lower() not in colours:
            raise ValueError('The street slab must use painted_trim and a listed accent colour.')
        used.add(colour.lower())
    if unused := colours - used:
        raise ValueError('Unused accent colour ' + ', '.join(sorted(unused)) + '; no finish uses it.')
    return paths


def compile_trace(trace):
    fixed = trace.get('fixed_axes')
    if 'fixed_axes' in trace:
        if (not isinstance(fixed, list) or not 1 <= len(fixed) <= 2
                or any(axis not in ('x', 'y') for axis in fixed)
                or len(set(fixed)) != len(fixed)):
            raise ValueError('Choose one or two different fixed axes, x or y.')
        if len(fixed) == 2 and 'max_stretch' in trace:
            raise ValueError('A house fixed both ways has no stretch limit.')
        for axis in fixed:
            for name in ('elastic', 'stretch'):
                if trace.get(name, {}).get(axis):
                    raise ValueError('A fixed axis must have no stretch zones.')
    if ('street_slab' in trace and isinstance(trace.get('foundation'), dict)
            and isinstance(trace['foundation'].get('materials'), dict)
            and trace['foundation']['materials'].get('slab') is not None):
        raise ValueError('street_slab conflicts with foundation.materials.slab; choose one slab finish.')
    if 'street_slab' in trace:
        slab = trace['street_slab']
        if (not isinstance(slab, dict) or slab.get('id') != 'painted_trim'
                or not isinstance(slab.get('color'), str)
                or not re.fullmatch(r'#[0-9a-fA-F]{6}', slab['color'])
                or slab['color'].lower() not in [c.lower() for c in trace.get('accents', []) if isinstance(c, str)]):
            raise ValueError('The street slab must use painted_trim and a listed accent colour.')
    if trace.get('derived_openings_rule'):
        trace = derive_openings(trace)
    elif trace.get('omit_derived_windows'):
        raise ValueError('Unused omit_derived_windows ids: ' + ', '.join(sorted(trace['omit_derived_windows'])))
    footprint = trace['footprint']
    x0, x1 = min(p[0] for p in footprint), max(p[0] for p in footprint)
    y0, y1 = min(p[1] for p in footprint), max(p[1] for p in footprint)
    cx, cy = (x0+x1)/2, (y0+y1)/2

    def point(p):
        return [round(p[0]-cx, 6), round(p[1]-cy, 6)]

    def polygon(p):
        return [point(v) for v in p]

    def rect(r):
        return point(r[:2]) + point(r[2:])

    b = dict(id='house', name='Demo suburban house', position=[0, 0], rotation=0,
             base=trace.get('base', 0), footprint=polygon(footprint), materials=deepcopy(trace['materials']),
             levels=[], walls=[], openings=[], porches=[], roof={'sections': [], 'extensions': []})
    if 'foundation' in trace:
        b['foundation'] = deepcopy(trace['foundation'])
    for level in trace['levels']:
        row = {k: deepcopy(v) for k, v in level.items() if k != 'outline'}
        row['outline'] = polygon(level['outline'])
        b['levels'].append(row)
    # A raised house with a sunken garage has one ground-storey datum and
    # ordinary room floor offsets. Wall loops retain the traced piece ids and
    # each wing's plate height independently of that storey's full outline.
    for loop in trace.get('wall_loops', trace['levels']):
        for i, start in enumerate(loop['outline']):
            wid = f'{loop["id"]}-w{i}'
            wall = dict(id=wid, level=loop.get('level', loop['id']), **{'from': point(start)},
                        to=point(loop['outline'][(i+1) % len(loop['outline'])]),
                        height=trace.get('wall_heights', {}).get(wid, loop.get('height', loop.get('ceiling'))), thickness=.5, exterior=True)
            if wid in trace.get('cladding_split', {}):
                wall['cladding_split'] = deepcopy(trace['cladding_split'][wid])
            b['walls'].append(wall)
    b['rooms'] = [{**deepcopy(room), 'polygon': polygon(room['polygon'])}
                  for room in trace.get('rooms', [])]
    # Shared garage/body partitions are ordinary interior walls. Short exposed
    # returns stay separate records rather than calling an entire carrier an
    # exterior surface behind its neighbour.
    for wid, pieces in trace.get('wall_segments', {}).items():
        index = next(i for i, w in enumerate(b['walls']) if w['id'] == wid)
        carrier = b['walls'][index]
        replacement = []
        for i, piece in enumerate(pieces):
            replacement.append({**carrier, 'id': wid if i == 0 else f'{wid}-{i}',
                                'from': point(piece['from']), 'to': point(piece['to']),
                                'exterior': piece['exterior']})
        b['walls'][index:index+1] = replacement
    wall_faces = trace.get('wall_faces', {})
    unused_faces = wall_faces.keys() - {w['id'] for w in b['walls'] if w['exterior']}
    if unused_faces:
        raise ValueError('Unused wall_faces ids: ' + ', '.join(sorted(unused_faces)))
    for wall in b['walls']:
        if wall['id'] in trace.get('wall_heights', {}):
            wall['height'] = trace['wall_heights'][wall['id']]
        if not wall['exterior']:
            wall.pop('cladding_split', None)
            continue
        if wall['id'] in trace.get('cladding_split', {}):
            wall['cladding_split'] = deepcopy(trace['cladding_split'][wall['id']])
        if wall['id'] in wall_faces:
            wall['faces'] = deepcopy(wall_faces[wall['id']])
    if trace.get('wall_footprints'):
        # The connected editor's own mitres and slab-rim carriers; these are
        # standard plan fields, not a second renderer geometry path.
        from services.twin_model_graph import footprints
        for level in b['levels']:
            walls = [w for w in b['walls'] if w['level'] == level['id']]
            points = sorted({tuple(w[k]) for w in walls for k in ('from', 'to')})
            ids = {p: str(i) for i, p in enumerate(points)}
            joined = [{**w, 'joints': [ids[tuple(w[k])] for k in ('from', 'to')]} for w in walls]
            faces = footprints({ids[p]: list(p) for p in points}, joined)
            for wall in walls:
                wall['footprint'] = faces[wall['id']]
    for wall, openings in trace['openings'].items():
        b['openings'].extend({**deepcopy(o), 'wall': wall} for o in openings)
    for s in trace['roof_sections']:
        s = deepcopy(s)
        s['rect'] = rect(s['rect'])
        if 'dormer_of' in s:
            s['dormer_of'] = rect(s['dormer_of'])
        b['roof']['sections'].append(s)
    for porch in trace['porches']:
        porch = deepcopy(porch)
        porch['polygon'] = polygon(porch['polygon'])
        for c in porch.get('columns', []):
            c['at'] = point(c['at'])
        for s in porch.get('stairs', []):
            s['at'] = point(s['at'])
        if 'skip' in porch.get('sides', {}):
            porch['sides']['skip'] = polygon(porch['sides']['skip'])
        b['porches'].append(porch)
    for kind in ('fixtures', 'lights', 'chimneys'):
        if kind not in trace:
            continue
        b[kind] = deepcopy(trace[kind])
        for item in b[kind]:
            if 'at' in item:
                item['at'] = point(item['at'])
            if 'rect' in item:
                item['rect'] = rect(item['rect'])
    for opening in trace.get('gable_openings', []):
        opening = deepcopy(opening)
        for k, offset in [('x', cx), ('y', cy)]:
            if k in opening:
                opening[k] = round(opening[k]-offset, 6)
        b['openings'].append(opening)
    for opening in b['openings']:
        if opening.pop('derived', None) == 'rule':
            opening['why'] = 'Derived by rule from front units; not photographic evidence.'
    plan, notes = normalize(dict(schema='chauffeur.twin.plan/2', units='ft', materials={}, site={}, buildings=[b]))
    if notes:
        raise ValueError('Trace was repaired instead of accepted: ' + '; '.join(notes))
    street_slab = trace.get('street_slab')
    accents = accent_finishes(trace, plan, street_slab)
    mapping = ({'elastic': {k: [[round(a-offset, 6), round(b-offset, 6)] for a, b in trace['elastic'].get(k, [])]
                           for k, offset in [('x', cx), ('y', cy)]}} if 'elastic' in trace else {})
    return dict(version=1, id=trace['id'], **{'class': trace['class']}, **mapping,
                **({'derived_openings_skipped': deepcopy(trace['derived_openings_skipped'])}
                   if 'service-door' in trace.get('derived_openings_skipped', {}) else {}),
                **({'max_stretch': trace['max_stretch']} if 'max_stretch' in trace else {}),
                frontage_ft=x1-x0, depth_ft=y1-y0,
                **({'fixed_axes': deepcopy(trace['fixed_axes'])} if 'fixed_axes' in trace else {}),
                **({'fit_outline': polygon(trace['fit_outline'])} if 'fit_outline' in trace else {}),
                **({'stretch': {k: [round(v-offset, 6) for v in trace['stretch'].get(k, [])]
                                for k, offset in [('x', cx), ('y', cy)]}} if 'stretch' in trace else {}),
                optional=[], source=deepcopy(trace['source']),
                **({'accent_finishes': accents} if accents else {}),
                **({'street_slab': deepcopy(street_slab)} if street_slab else {}), plan=plan)


def refresh_house_exports(template, directory):
    """Export every authored house; retain the proof's three demo sizes."""
    directory.mkdir(parents=True, exist_ok=True)
    # Keep the historic proof filenames, with honest dimensions and labels
    # when protecting rigid parts lowers the legal fit range below 20%.
    fit_limit = min(.2, axis_limit(template, 'x'))
    fits = [0, -fit_limit, fit_limit] if template['id'] == 'suburban_1990s_a' else [0]
    script = r"""
import {readFileSync} from 'node:fs';
import {registerHooks} from 'node:module';
registerHooks({load(url,ctx,next){return url.startsWith('file:')&&url.endsWith('.js')
 ? {...next(url,{...ctx,format:'module'}),format:'module'} : next(url,ctx);}});
const {url,template:t,fits}=JSON.parse(readFileSync(0,'utf8'));
const {stretchPlan,axisLimit}=await import(url);
console.log(JSON.stringify(fits.map(f=>stretchPlan(t.plan,t,[Math.sign(f)*Math.min(Math.abs(f),axisLimit(t,'x'))*t.frontage_ft,0]))));
"""
    url = (Path(__file__).resolve().parents[1] / 'static/twin/neighbourhood/templates.js').as_uri()
    result = subprocess.run(['node', '--input-type=module', '-e', script],
                            input=json.dumps(dict(url=url, template=template, fits=fits)),
                            capture_output=True, text=True, encoding='utf-8', check=True, timeout=30)
    documents = []
    for suffix, fit, plan in zip(('', '_s080', '_s120'), fits, json.loads(result.stdout)):
        normalized, notes = normalize(plan)
        if notes or normalized != plan:
            raise ValueError('Stretched export needs repair: ' + '; '.join(notes))
        path = directory / f'neighbourhood_template_{template["id"]}{suffix}.house.json'
        document = (json.loads(path.read_text(encoding='utf-8')) if path.exists() else dict(
            format='chauffeur-house', format_version=1,
            id=uuid5(NAMESPACE_URL, 'chauffeur-demo:'+template['id']+suffix).hex,
            name=f'Demo template {template["id"]} ' + {'': '100%', '_s080': '80%', '_s120': '120%'}[suffix],
            created_at='2026-12-14T00:00:00Z', created_by=None, thumbnail=None,
            summary=dict(building_count=len(plan['buildings']),
                         room_count=sum(len(b.get('rooms', [])) for b in plan['buildings']))))
        document['model'] = plan
        document['name'] = f'Demo template {template["id"]} {(1+fit)*100:.3f}%'
        body = plan['buildings'][0]
        roof = max(body['roof']['sections'],
                   key=lambda s: (s['rect'][2]-s['rect'][0])*(s['rect'][3]-s['rect'][1]))
        document['size'] = 0
        # A ground level that carries a full gable can pass the summary's 20 ft limit.
        document.setdefault('state', dict(
            place=dict(buildings=[dict(id=body['id'], name=body['name'], kind='main_house',
                shell=dict(storeys=len({l['elevation'] for l in body['levels']}),
                           wall_height=min(20, body['levels'][0]['ceiling']), roof=roof['kind'],
                           pitch=roof['pitch'], door_side='front'))],
                lot=dict(front_bearing_deg=180), photo_tags={}),
            sources=[], page_roles=[], registrations=[]))
        for _ in range(4):
            document['size'] = len(json.dumps(document, ensure_ascii=False, allow_nan=False).encode('utf-8'))
        documents.append((path, document))
    for path, document in documents:
        path.write_text(json.dumps(document, indent=2, ensure_ascii=False)+'\n', encoding='utf-8')


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('input', type=Path)
    parser.add_argument('output', type=Path)
    parser.add_argument('--house-exports', type=Path,
                        help='Export authored demo houses (and the proof\'s three sizes) here; requires Node.')
    parser.add_argument('--derive-openings', action='store_true',
                        help='Apply the side/rear rule and refresh its attributed source trace too.')
    args = parser.parse_args()
    trace = json.loads(args.input.read_text(encoding='utf-8'))
    if args.derive_openings:
        trace = derive_openings(trace)
        args.input.write_text(json.dumps(trace, indent=2, ensure_ascii=False)+'\n', encoding='utf-8')
    template = compile_trace(trace)
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(template, indent=2, ensure_ascii=False)+'\n', encoding='utf-8')
    if args.house_exports:
        refresh_house_exports(template, args.house_exports)


if __name__ == '__main__':
    main()
