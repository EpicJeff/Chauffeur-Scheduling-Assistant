"""Pure roof sections from block geometry and observed photo sides.

The plan supplies measurements and end styles for sides the photos do not
resolve. Coordinates are in feet,
with the street at y0. Per-side pitches place a shared ridge using the same
two intersecting eave planes as twin_roof.js.
"""

from copy import deepcopy
from math import hypot, isfinite
import re
from services.twin_photo_metrology import weighted_estimate
from services.twin_plan import _roof_entries
from services.twin_model_supports import CHOICE_FIELDS


_SIDES = {'left': 'x0', 'right': 'x1', 'front': 'y0', 'rear': 'y1'}
_STYLES = {'gable_end': 'gable', 'clipped_gable_end': 'clip', 'slope': 'hip'}
_UNSEEN = ('hidden', 'conflict')


def ridge_form(kind, ridge, styles):
    """Use the same end vocabulary for a drawing and a photo observation."""
    keys = (ridge + '0', ridge + '1')
    ends = {end: _STYLES.get(styles[end], styles[end]) for end in keys if end in styles}
    resolved = {end: ends.get(end, kind) for end in keys}
    result = 'hip' if all(style == 'hip' for style in resolved.values()) else 'gable'
    return result, ends if kind == result else resolved


def pitch_from_evidence(kind, drawn=None, photos=None, *, elevation=None):
    if kind == 'flat':
        return 0, 'drawn' if drawn == 0 else 'elevation' if elevation == 0 else 'default'
    for pitch, source in ((drawn, 'drawn'), (elevation, 'elevation'), (photos, 'photos')):
        if _number(pitch, 0) > 0:
            return pitch, source
    return (3 if kind == 'shed' else 8), 'default'


def _number(value, default):
    return value if type(value) in (int, float) and isfinite(value) else default


def _pitch(value):
    return max(3, min(14, _number(value, 8)))


def has_drawn_roof_form(plan):
    """A printed or elevation slope backs the drawing's roof form."""
    return plan.get('pitch_source') in (None, 'drawn', 'elevation') and _number(plan.get('pitch'), None) is not None


def _photo_list(numbers):
    numbers = list(map(str, numbers))
    if len(numbers) == 1:
        return 'photo ' + numbers[0]
    return 'photos ' + ', '.join(numbers[:-1]) + ' and ' + numbers[-1]


def _dedupe_photo_flag(text, place):
    sentences = re.split(r'(?<=[.!?])\s+(?=[A-Z])', text)
    seen, kept = set(), []
    shared = 'the photos show one slope across these blocks'
    for sentence in sentences:
        key = sentence.casefold().removeprefix(f'for {place.lower()}, ').rstrip('.')
        if key in seen or (key == 'the photos do not clearly show one roof here' and shared in text.casefold()):
            continue
        seen.add(key)
        kept.append(sentence)
    return ' '.join(kept)


def _across(section):
    return (1, ('y0', 'y1')) if section['ridge'] == 'x' else (0, ('x0', 'x1'))


def _ridge(section):
    if section['kind'] == 'flat':
        return (section['rect'][1] + section['rect'][3]) / 2, section['plate']
    if section['kind'] == 'shed':
        axis = 0 if section['low_side'].startswith('x') else 1
        rect = section['rect']
        pitch = section.get('pitches', {}).get(section['low_side'], section['pitch'])
        high = rect[axis + (2 if section['low_side'].endswith('0') else 0)]
        return high, section['plate'] + (rect[axis + 2] - rect[axis]) * pitch / 12
    axis, ends = _across(section)
    lo, hi = section['rect'][axis], section['rect'][axis + 2]
    pitches = section.get('pitches', {})
    a, b = (pitches.get(end, section['pitch']) / 12 for end in ends)
    at = (a * lo + b * hi) / (a + b)
    return at, section['plate'] + a * (at - lo)


def _shared_edge(a, b, along=None, *, gap_tolerance=.5):
    """Share a wall edge (within the block snap tolerance), not just a corner."""
    shared = 0
    for axis in (0, 1) if along is None else (along,):
        other = 1 - axis
        gap = min(abs(a[axis + 2] - b[axis]), abs(b[axis + 2] - a[axis]))
        overlap = min(a[other + 2], b[other + 2]) - max(a[other], b[other])
        if gap <= gap_tolerance and overlap > .5:
            shared = max(shared, overlap)
    return shared


def _neighbours(a, b, along=None):
    return _shared_edge(a, b, along) > 0


def _shared_end(block, blocks, side):
    end = _SIDES[side]
    axis = 0 if end.startswith('x') else 1
    other = 1 - axis
    rect = block['rect']
    edge = axis + (2 if end.endswith('1') else 0)
    opposite = axis + (0 if end.endswith('1') else 2)
    return any(neighbour is not block
               and abs(rect[edge] - neighbour['rect'][opposite]) <= .5
               and min(rect[other + 2], neighbour['rect'][other + 2])
                   - max(rect[other], neighbour['rect'][other]) >= (rect[other + 2] - rect[other]) / 2
               for neighbour in blocks)


def _end_flags(block, blocks, section, observations, plan_ends):
    kinds = {side: observations.get('sides', {}).get(side, {}).get('kind', 'hidden') for side in _SIDES}
    place = _place(block, blocks)
    flags = []
    for kind in ('hidden', 'conflict'):
        sides = [side for side, end in _SIDES.items() if end.startswith(section['ridge'])
                 and kinds[side] == kind and not _shared_end(block, blocks, side)
                 and (kind != 'hidden' or end not in plan_ends)]
        if not sides:
            continue
        plural = len(sides) > 1
        subject = ' and '.join(sides) + (' ends' if plural else ' end')
        reason = ('were' if plural else 'was') + ' not visible in the photos' if kind == 'hidden' else (
            'look different between photos' if plural else 'looks different between photos')
        styles = [section.get('ends', {}).get(_SIDES[side], section['kind']) for side in sides]
        names = {'hip': 'hip', 'gable': 'gable', 'clip': 'clipped gable'}
        if plural:
            made = 'them ' + ' and '.join(names[style] + 's' for style in dict.fromkeys(styles))
        else:
            made = 'it a ' + names[styles[0]]
        flag = {'block': block['id'], 'sides': sides,
                'text': f'{place}: its {subject} {reason}; I made {made}.'}
        if not plural:
            flag['side'] = sides[0]
        flags.append(flag)
    return flags


def _place(block, blocks):
    """Describe a position without leaking generated ids into a build log."""
    def centre(b, axis):
        return (b['rect'][axis] + b['rect'][axis + 2]) / 2

    def area(b):
        r = b['rect']
        return (r[2] - r[0]) * (r[3] - r[1])

    extent = [(min(b['rect'][a] for b in blocks), max(b['rect'][a + 2] for b in blocks))
              for a in (0, 1)]

    def words(b):
        positions = []
        for axis, labels in ((0, ('left', 'middle', 'right')), (1, ('front', '', 'rear'))):
            lo, hi = extent[axis]
            at = centre(b, axis)
            positions.append(labels[0] if at < lo + (hi - lo) / 3 else
                             labels[2] if at > hi - (hi - lo) / 3 else labels[1])
        if b.get('storey') == 'upper':
            positions.append('upper')
        return tuple(w for w in positions if w)

    position = words(block)
    peers = [b for b in blocks if words(b) == position]
    qualifiers = []
    # Resolve shared coarse positions using size, then progressively finer
    # positions. Every qualifier comes from geometry, never a generated id.
    while len(peers) > 1:
        measures = [(area, ('small', 'large')),
                    (lambda b: centre(b, 0), ('further left', 'further right')),
                    (lambda b: centre(b, 1), ('further front', 'further rear'))]
        for measure, labels in measures:
            lo, hi = min(map(measure, peers)), max(map(measure, peers))
            if hi - lo > 1e-9:
                midpoint = (lo + hi) / 2
                lower = measure(block) <= midpoint
                qualifiers.append(labels[0] if lower else labels[1])
                peers = [b for b in peers if (measure(b) <= midpoint) == lower]
                break
        else:
            break  # Coincident, identical blocks have no distinct physical place.
    return 'The ' + ' '.join(qualifiers + list(position) + ['roof'])


def _align_ridges(sections, fixed):
    """Align connected parallel gables, retaining each block's mean pitch.

    Solving for the two eave pitches keeps rects and plates on their walls.
    Intersect their feasible intervals first so no slope leaves 3..14.
    A person's section is an immovable anchor.
    """
    excluded = set()
    remaining = {i for i, s in enumerate(sections) if s['kind'] == 'gable'}
    while remaining:
        first = min(remaining)
        group, pending = [], [first]
        remaining.remove(first)
        while pending:
            i = pending.pop()
            group.append(i)
            s = sections[i]
            along = 0 if s['ridge'] == 'x' else 1
            for j in sorted(remaining):
                t = sections[j]
                if s['ridge'] == t['ridge'] and _neighbours(s['rect'], t['rect'], along):
                    remaining.remove(j)
                    pending.append(j)
        if len(group) < 2:
            continue
        intervals = {}
        for i in group:
            s = sections[i]
            axis, _ = _across(s)
            lo, hi = s['rect'][axis], s['rect'][axis + 2]
            scale = (hi - lo) / (2 * s['pitch'])
            low = max(lo + 3 * scale, hi - 14 * scale)
            high = min(lo + 14 * scale, hi - 3 * scale)
            if i in fixed:
                low = high = _ridge(s)[0]
            intervals[i] = low, high
        lower = max(low for low, high in intervals.values())
        upper = min(high for low, high in intervals.values())
        if lower > upper + 1e-9:
            # At an interval boundary every feasible run can be found among
            # the blocks containing that point. Only connected runs count.
            along = 0 if sections[first]['ridge'] == 'x' else 1
            adjacency = {i: {j for j in group if j != i and
                            _neighbours(sections[i]['rect'], sections[j]['rect'], along)}
                         for i in group}
            runs = []
            for point in sorted({v for interval in intervals.values() for v in interval}):
                available = {i for i, (low, high) in intervals.items() if low <= point <= high}
                while available:
                    run, pending = set(), [min(available)]
                    while pending:
                        i = pending.pop()
                        if i not in available:
                            continue
                        available.remove(i)
                        run.add(i)
                        pending.extend(adjacency[i] & available)
                    runs.append(tuple(sorted(run)))
            selected = min(runs, key=lambda run: (-len(run), run))
            excluded.update(set(group) - set(selected))
            group = selected
            lower = max(intervals[i][0] for i in group)
            upper = min(intervals[i][1] for i in group)
        target = sum(_ridge(sections[i])[0] for i in group) / len(group)
        target = max(lower, min(upper, target))
        for i in group:
            if i in fixed:
                continue
            s = sections[i]
            axis, ends = _across(s)
            lo, hi = s['rect'][axis], s['rect'][axis + 2]
            if abs(_ridge(s)[0] - target) < 1e-9:
                continue
            s['pitches'] = {
                ends[0]: _pitch(2 * s['pitch'] * (hi - target) / (hi - lo)),
                ends[1]: _pitch(2 * s['pitch'] * (target - lo) / (hi - lo)),
            }
    return excluded


def _inherit_unseen(blocks, sections, observations, fixed):
    unseen = {i for i, b in enumerate(blocks) if i not in fixed and
              all(observations.get(b['id'], {}).get('sides', {}).get(side, {}).get('kind', 'hidden')
                  in _UNSEEN for side in _SIDES)}
    known = set(range(len(blocks))) - unseen
    while unseen:
        inferred = {}
        for i in sorted(unseen):
            neighbours = [(j, _shared_edge(sections[i]['rect'], sections[j]['rect'])) for j in known]
            neighbours = [(j, length) for j, length in neighbours if length]
            if neighbours:
                # A geometry tie-break keeps this independent of input order.
                j, _ = min(neighbours, key=lambda pair: (-pair[1], tuple(sections[pair[0]]['rect'])))
                inferred[i] = sections[j]
        if not inferred:
            break
        for i, neighbour in inferred.items():
            section = sections[i]
            section['kind'] = neighbour['kind']
            if 'ridge' in neighbour:
                section['ridge'] = neighbour['ridge']
            else:
                section.pop('ridge', None)
            section.pop('ends', None)
            if section['kind'] == 'shed':
                section['low_side'] = neighbour['low_side']
                if section['pitch_source'] == 'default':
                    section['pitch'], _ = pitch_from_evidence('shed')
            elif section['kind'] == 'flat':
                section['pitch'], section['pitch_source'] = pitch_from_evidence('flat')
        unseen.difference_update(inferred)
        known.update(inferred)


def _dormers(block, section, sides, evidence, flags, place, cross_gables=()):
    result = []
    axis, eaves = _across(section)
    along = 1 - axis
    rect = section['rect']
    ridge_at, _ = _ridge(section)
    for side, end in _SIDES.items():
        photo = sides.get(side, {})
        targets = [d for d in evidence.get('dormers', [])
                   if d.get('side') == side and _number(d.get('centre'), None) is not None]
        if end not in eaves:
            continue
        if photo.get('kind') == 'slope' and targets:
            flags.append({'block': block['id'], 'side': side, 'text':
                          f'{place} shows a plain slope instead of the drawn dormer on its {side} side; please check it.'})
        drawings_only = photo.get('kind', 'hidden') in _UNSEEN and bool(targets)
        if photo.get('kind') != 'dormer' and not drawings_only:
            continue
        if drawings_only:
            flags.append({'block': block['id'], 'side': side, 'text':
                          f'{place} has a dormer on its {side} side from the drawings only; please check it.'})
        centre = _number(photo.get('centre'), None)
        target = min(targets, key=lambda d: abs(d['centre'] - centre)) if targets and centre is not None else (
            targets[0] if targets else {})
        lo, hi = rect[along], rect[along + 2]
        drawn = bool(target.get('drawn_gable'))
        if target and (drawn or centre is None or abs(target['centre'] - centre) <= 2):
            centre, width = target['centre'], target.get('width', photo.get('width'))
        elif side in cross_gables:
            centre, width = (lo + hi) / 2, (hi - lo) / 3
        else:
            width = photo.get('width')
        width = max(.5, min(hi - lo, _number(width, (hi - lo) / 3)))
        centre = max(lo + width / 2, min(hi - width / 2, _number(centre, (lo + hi) / 2)))
        dormer_rect = list(rect)
        dormer_rect[along], dormer_rect[along + 2] = centre - width / 2, centre + width / 2
        if end.endswith('0'):
            if drawn and target.get('edge', ridge_at) < ridge_at:
                dormer_rect[axis] = target['edge']
            dormer_rect[axis + 2] = ridge_at
        else:
            dormer_rect[axis] = ridge_at
            if drawn and target.get('edge', ridge_at) > ridge_at:
                dormer_rect[axis + 2] = target['edge']
        result.append({**deepcopy(section), 'id': f"roof-{block['id']}-dormer-{len(result) + 1}",
                       'kind': 'gable', 'ridge': 'y' if section['ridge'] == 'x' else 'x',
                       'rect': dormer_rect})
        # The cross gable has its own two plain gable ends and symmetric pitch.
        result[-1].pop('ends', None)
        result[-1].pop('pitches', None)
        result[-1].pop('block', None)
        result[-1].pop('drawn_gable', None)
        result[-1]['parent_block_rect'] = list(block['rect'])
        if drawn:
            result[-1]['drawn_gable'] = target['drawn_gable']
            if target.get('level'):
                result[-1]['level'] = target['level']
            if target.get('plate') is not None:
                result[-1]['plate'] = target['plate']
    return result


def ridge_direction(rect, kinds, plan, plan_ends):
    beside = {'front': ('left', 'right'), 'rear': ('left', 'right'),
              'left': ('front', 'rear'), 'right': ('front', 'rear')}
    cross = [side for side, opposite in (('front', 'rear'), ('rear', 'front'),
                                         ('left', 'right'), ('right', 'left'))
             if kinds[side] == 'gable_end' and kinds[opposite] == 'slope'
             and not any(kinds[b] == 'slope' for b in beside[side])
             and _SIDES[side] not in plan_ends]
    if cross:
        return ('x' if cross[0] in ('front', 'rear') else 'y'), cross
    votes = {axis: sum(kinds[side] in ('gable_end', 'clipped_gable_end')
                       for side, end in _SIDES.items() if end.startswith(axis)) for axis in ('x', 'y')}
    fallback = plan.get('ridge')
    if fallback not in ('x', 'y'):
        fallback = 'x' if rect[2] - rect[0] >= rect[3] - rect[1] else 'y'
    return (max(votes, key=votes.get) if votes['x'] != votes['y'] else fallback), cross


def apply_gable(section, reading, plan=None, *, protected=False, members=(), floors=None, house=None, height=None,
                observed_sides=None, measured_ends=None):
    """Apply one accepted edge measurement; return a plain review line if needed.

    Kept draft carriers use the same precedence and form rules as block roofs.
    The caller owns the section copy. No measurement is allowed to change a
    support, a diagnostic ghost, or a person's roof.
    """
    from services.twin_model_supports import is_supported
    from services.twin_roof_photos import clears_upper_floor
    from services.twin_wing_roofs import opening_above

    plan = section if plan is None else plan
    if (not reading or protected or section.get('protected') or section.get('src', {}).get('person')
            or section.get('pitch_source') == 'person' or section.get('state') == 'ghost'
            or section.get('ghost') or is_supported(section) or section.get('support')
            or section.get('supports') or section.get('gambrel') or section['kind'] not in ('gable', 'hip')):
        return None, False
    trial = deepcopy(section)
    messages = []
    pitch = reading['pitch']
    printed = has_drawn_roof_form(section)
    if printed and abs(pitch-section['pitch']) > reading['error']:
        messages.append(f'The photos show a {pitch:g}:12 slope here; the drawings give '
                        f'{section["pitch"]:g}:12. I kept the drawings.')
    elif not printed:
        trial.update(pitch=pitch, pitch_source='photos')
        trial.pop('pitches', None)
    drawn_form = has_drawn_roof_form(plan)
    ridge = reading['ridge']
    if ridge != trial.get('ridge'):
        if drawn_form:
            messages.append('The photos show a different ridge direction here. I kept the drawings.')
        else:
            trial['ridge'] = ridge
            trial.pop('ends', None)
            trial.pop('pitches', None)
    if ridge == trial.get('ridge'):
        ends = dict.fromkeys((ridge+'0', ridge+'1'), trial['kind']) | trial.get('ends', {})
        # A photo may already show the near end as a gable, so compare what the
        # plan guessed, not the form the observations have corrected.
        guessed_ends = (dict.fromkeys(ends, plan.get('kind')) | plan.get('ends', {})
                        if plan.get('ridge') == ridge else dict(ends))
        for end in reading['ends']:
            if drawn_form and ends.get(end, 'gable') != 'gable':
                messages.append('The photos show a gable here. I kept the roof end from the drawings.')
            else:
                ends[end] = 'gable'
                opposite = ridge + str(1-int(end[1]))
                side = next(side for side, key in _SIDES.items() if key == opposite)
                # Kept draft roofs have no observations; their far end stays.
                if (not drawn_form and observed_sides is not None
                        and guessed_ends.get(end) in ('hip', 'clip')
                        and guessed_ends.get(opposite) == guessed_ends[end] == ends.get(opposite)
                        and observed_sides.get(side, {}).get('kind', 'hidden') == 'hidden'
                        and opposite not in (measured_ends or {})):
                    ends[opposite] = 'gable'
        trial['kind'], trial['ends'] = ridge_form('gable', ridge, ends)
    allowance = trial['pitch']/12 if any(b.get('wing_profile') for b in members) else 0
    if members and (not clears_upper_floor(trial, members, floors or {}, allowance=allowance)
                    or any(opening_above(trial, b, house or {}, floors or {}, before=section)
                           for b in members if b.get('storey') == 'upper')):
        return 'The measured slope would cut into the upstairs rooms or windows. I kept the earlier roof.', False
    if height and not printed:
        across, _ = _across(trial)
        height_error = reading['error'] * (trial['rect'][across+2]-trial['rect'][across])/24
        if abs(_ridge(trial)[1]-height['height']) > hypot(height_error, height['error']):
            messages.append('The gable slope and the ridge height in the photos disagree. Check this roof.')
    section.clear()
    section.update(trial)
    # One short line per roof, with the most actionable conflict first.
    return next(iter(messages), None), not printed


def _follow_gable_neighbours(blocks, sections, baseline, anchors, fixed, gables):
    """Keep an estimated, collinear neighbour joined to its measured anchor."""
    from services.twin_roof_photos import clears_upper_floor
    from services.twin_wing_roofs import opening_above

    refused = {}
    pending, known = set(range(len(blocks))) - fixed - anchors, set(anchors)
    while pending:
        changes = []
        for i in sorted(pending):
            s, old = sections[i], baseline[i]
            if s['kind'] != 'gable' or s['pitch_source'] not in ('default', 'photos'):
                continue
            for j in sorted(known):
                other = baseline[j]
                if (old['kind'] != 'gable' or other['kind'] != 'gable'
                        or s['ridge'] != sections[j].get('ridge') or old['ridge'] != other['ridge']
                        or not _neighbours(old['rect'], other['rect'], 'xy'.index(old['ridge']))
                        or max(abs(a-b) for a,b in zip(_ridge(old), _ridge(other))) > .01):
                    continue
                axis, _ = _across(s)
                pitch = 24*(_ridge(sections[j])[1]-s['plate'])/(s['rect'][axis+2]-s['rect'][axis])
                if 3 <= pitch <= 14:
                    trial = {**s, 'pitch': pitch}
                    trial.pop('pitches', None)
                    members = [b for b in gables.get('blocks', blocks)
                               if b['id'] in blocks[i].get('members', [])]
                    allowance = pitch/12 if blocks[i].get('wing_profile') else 0
                    if members and (not clears_upper_floor(trial, members, gables.get('floors', {}), allowance=allowance)
                                    or any(opening_above(trial, b, gables.get('house', {}), gables.get('floors', {}),
                                                         before=sections[i])
                                           for b in members if b.get('storey') == 'upper')):
                        refused[blocks[i]['id']] = ('Following the measured ridge would cut into the upstairs rooms or windows. '
                                                   'I kept the earlier roof.')
                        continue
                    refused.pop(blocks[i]['id'], None)
                    changes.append((i, pitch))
                    break
        if not changes:
            break
        for i, pitch in changes:
            sections[i]['pitch'] = pitch
            sections[i].pop('pitches', None)
            pending.remove(i)
            known.add(i)
    return refused


def derive_roof(blocks, observations, evidence, choices, measurements=None, gables=None):
    """Return (derived sections, plain review flags), without mutating inputs.

    Person choices match all four rect edges within one foot and are applied
    before alignment or checks. An unseen side takes its drawn form if present.
    A block with neither photo nor plan form can follow an adjacent roof.
    """
    sections, flags, fixed = [], [], set()
    measured_pitches = {}
    gable_pitches = (gables or {}).get('pitches', {})
    gable_locked, gable_lines = set(), {}
    baseline = (gables or {}).get('baseline')
    if gable_pitches and baseline is None:
        baseline, _ = derive_roof(deepcopy(blocks), deepcopy(observations), deepcopy(evidence),
                                  deepcopy(choices), deepcopy(measurements))
    measured_blocks = (measurements or {}).get('blocks', {})
    measured_spans = {tuple(sorted(span['members'])) for span in (measurements or {}).get('merges', [])}
    photo_flags = deepcopy((measurements or {}).get('flags', []))
    observations = deepcopy(observations)
    cross_gables = {}
    plan_ends_by_block, known_forms, printed_pitches = {}, set(), set()
    choices = _roof_entries({'choices': choices}, 'choices')
    used_choices = set()
    for block in blocks:
        key, rect = block['id'], block['rect']
        obs, plan = observations.get(key, {}), evidence.get(key, {})
        matches = [(max(abs(a - b) for a, b in zip(rect, c['rect'])), i, c)
                   for i, c in enumerate(choices) if i not in used_choices
                   and isinstance(c.get('rect'), (list, tuple)) and len(c['rect']) == 4]
        match = min(matches, key=lambda item: (item[0], item[1])) if matches else None
        chosen = match and match[0] <= 1
        members = block.get('members')
        measured_roof = measured_blocks.get(key, {}) if not chosen and (
            not members or tuple(sorted(members)) in measured_spans) else {}
        gambrel = plan.get('gambrel') if measured_roof else None
        if gambrel:
            measured_roof = {}
        plan_kind = plan.get('kind')
        plan_ends = plan.get('ends', {})
        if plan_kind == 'hip' and plan_ends:
            plan_ends = {**dict.fromkeys((plan['ridge'] + '0', plan['ridge'] + '1'), 'hip'), **plan_ends}
        plan_ends_by_block[key] = plan_ends
        low_side = obs.get('low_side') or plan.get('low_side')
        sides = obs.get('sides', {})
        kinds = {side: sides.get(side, {}).get('kind', 'hidden') for side in _SIDES}
        # A gable facing a plain opposite slope is a cross gable on an eave,
        # never an end of the block's ridge. Normalize before per-end inference.
        # When a side beside it is seen sloping too, the ridge runs toward the
        # gable: that is a real gable end with a hipped far end (ruling R22).
        ridge, cross_gables[key] = ridge_direction(rect, kinds, plan, plan_ends)
        drawn_form = has_drawn_roof_form(plan)
        measured_ends = measured_roof.get('ends', {})
        if gambrel and plan.get('ridge') in ('x', 'y'):
            ridge, low_side, cross_gables[key] = plan['ridge'], None, []
        if measured_ends:
            if not drawn_form and not obs.get('low_side'):
                ridge = measured_roof['ridge']
                low_side = None
                if plan_kind in ('flat', 'shed'):
                    plan_kind = None
                measured_sides = {side for side, end in _SIDES.items() if end in measured_ends}
                cross_gables[key] = [side for side in cross_gables[key] if side not in measured_sides]
            elif drawn_form and plan_kind in ('gable', 'hip') and plan.get('ridge') in ('x', 'y'):
                ridge = plan['ridge']
                if measured_roof['ridge'] != ridge:
                    photo_flags.append({'block': key, 'text': (
                        f'For {_place(block, blocks).lower()}, the photos suggest a different ridge direction. '
                        'I kept the ridge direction from the drawings.')})
        for side in cross_gables[key]:
            sides[side]['kind'] = kinds[side] = 'dormer'
        if block.get('members'):
            ridge = block['ridge']
        styles = {end: kinds[side] if kinds[side] in _STYLES else plan_ends.get(end, 'gable')
                  for side, end in _SIDES.items()}
        if measured_roof.get('ridge') == ridge:
            drawn_ends = dict(plan_ends) if drawn_form else {}
            if drawn_form and plan_kind in ('gable', 'hip') and plan.get('ridge') == ridge:
                for slot in (0, 1):
                    drawn_ends.setdefault(ridge + str(slot), plan_kind)
            for side, end in _SIDES.items():
                if end in measured_ends:
                    style = measured_ends[end]
                    if end in drawn_ends and drawn_ends[end] != style:
                        kept = drawn_ends[end]
                        name = 'clipped gable' if kept == 'clip' else kept
                        photo_flags.append({'block': key, 'text': (
                            f'For {_place(block, blocks).lower()}, the photo measurement suggests a {style} '
                            f'at the {side} end. I kept the {name} from the drawings.')})
                        style = kept
                    styles[end] = style
                    kinds[side] = {'gable': 'gable_end', 'clip': 'clipped_gable_end', 'hip': 'slope'}[style]
                    sides[side] = {**sides.get(side, {}), 'kind': kinds[side]}
            if measured_ends:
                obs['sides'] = sides
                observations[key] = obs
        if gambrel:
            styles.update({ridge + '0': 'gable', ridge + '1': 'gable'})
        kind, ends = ridge_form('gable', ridge, styles)
        if low_side:
            kind = 'shed'
        elif plan_kind == 'flat':
            kind = 'flat'
        guessed_kind = plan.get('kind')
        if measured_ends and not drawn_form and guessed_kind in ('shed', 'flat') and kind != guessed_kind:
            photo_flags.append({'block': key, 'text': (
                f'For {_place(block, blocks).lower()}, the photos changed the guessed {guessed_kind} roof to {kind}.')})
        if plan_ends or plan_kind in ('shed', 'flat') or obs.get('low_side'):
            known_forms.add(len(sections))

        plan_pitch, photo_pitch = _number(plan.get('pitch'), None), _number(obs.get('pitch'), None)
        source = plan.get('pitch_source')
        if source is None and plan_pitch is not None and kind in ('gable', 'hip'):
            # Historical reads had no provenance and used the original pitch bounds.
            pitch, pitch_source = _pitch(plan_pitch), 'drawn'
        else:
            drawn = plan_pitch if source in (None, 'drawn') else None
            measured = photo_pitch if photo_pitch is not None else plan_pitch if source == 'photos' else None
            pitch, pitch_source = pitch_from_evidence(
                kind, drawn, measured, elevation=plan_pitch if source == 'elevation' else None)
            if pitch_source == 'drawn':
                printed_pitches.add(len(sections))
        if block.get('carried_pitch') and pitch_source not in ('drawn', 'elevation'):
            pitch, pitch_source = block['carried_pitch']
        section = {'id': f'roof-{key}', 'rect': list(rect), 'block': list(rect),
                   'level': block['level'], 'kind': kind,
                   'plate': block['plate'], 'pitch': pitch, 'overhang': 1,
                   'pitch_source': pitch_source,
                   'src': {'sheet': '', 'page': 0, 'step': 'roof_blocks'}}
        if kind == 'shed':
            section['low_side'] = low_side
        elif kind in ('gable', 'hip'):
            section.update(ridge=ridge, ends=ends)
            if gambrel:
                section['gambrel'] = deepcopy(gambrel)
                known_forms.add(len(sections))
            if plan.get('drawn_gable') and ridge == plan.get('ridge'):
                section['drawn_gable'] = plan['drawn_gable']
        if source == 'drawn' and plan.get('pitches') and (kind == 'shed' or ridge == plan.get('ridge')):
            section['pitches'] = deepcopy(plan['pitches'])
        if block.get('wing_profile'):
            # Use the same planes that passed the upper-floor clearance test.
            for field in ('low_side', 'ends', 'pitches'):
                section.pop(field, None)
            section.update(deepcopy(block['wing_profile']))
            known_forms.add(len(sections))
        if block.get('wing_flag'):
            photo_flags.append({'block': key, 'text': block['wing_flag']})
        if chosen:
            _, choice_index, choice = match
            used_choices.add(choice_index)
            fixed.add(len(sections))
            for field in ('kind', 'ridge', 'pitch', 'plate', 'overhang', 'low_side', *CHOICE_FIELDS):
                if field in choice:
                    section[field] = deepcopy(choice[field])
            # A changed kind must inherit its own ends, not the photo's form.
            if 'kind' in choice:
                section.pop('ends', None)
            elif section.get('ridge', ridge) != ridge:
                _, section['ends'] = ridge_form(section['kind'], section['ridge'], styles)
                if all(style == 'gable' for style in section['ends'].values()):
                    section.pop('ends')
            if 'ends' in choice:
                section['ends'] = deepcopy(choice['ends'])
            if section['kind'] in ('shed', 'flat'):
                closed = {k:v for k,v in section.get('ends', {}).items() if k.isdigit()}
                section.pop('ends', None)
                if closed: section['ends'] = closed
                if section['kind'] == 'shed':
                    section.setdefault('low_side', 'y0' if section.get('ridge', ridge) == 'x' else 'x0')
            else:
                section.setdefault('ridge', ridge)
                section.pop('low_side', None)
            if 'pitch' in choice:
                section['pitch_source'] = 'person'
            if section['kind'] == 'flat':
                section['pitch'] = 0
            elif section['kind'] in ('gable', 'hip'):
                section['pitch'] = _pitch(section['pitch'])
        else:
            place = _place(block, blocks)
            if measured_roof and kind != 'flat' and (kind == 'shed' or measured_roof['ridge'] == ridge):
                printed = pitch_source in ('drawn', 'elevation')
                if abs(measured_roof['pitch'] - pitch) > measured_roof['pitch_error']:
                    drawing = (f'I kept the {pitch:g}:12 slope from the drawings.'
                               if printed else 'The drawings give no slope.')
                    photo_flags.append({'block': key, 'text': (
                        f'For {place.lower()}, {_photo_list(measured_roof["photos"])} '
                        f'put the ridge at {measured_roof["height"]:.1f} ft '
                        f'(within {measured_roof["error"]:.1f} ft). {drawing}')})
                if not printed:
                    section.update(pitch=measured_roof['pitch'], pitch_source='photos')
                    measured_pitches[len(sections)] = measured_roof
            for side in cross_gables[key]:
                opposite = {'front': 'rear', 'rear': 'front', 'left': 'right', 'right': 'left'}[side]
                flags.append({'block': key, 'side': side, 'text':
                              f'{place}: the {side} gable was read as a dormer, because the {opposite} slopes; please check it.'})
            if section['kind'] in ('gable', 'hip'):
                for side, kind in kinds.items():
                    if kind in ('gable_end', 'clipped_gable_end') and not _SIDES[side].startswith(section['ridge']):
                        flags.append({'block': key, 'side': side, 'text':
                                      f'{place}: the {side} side shows a gable end where this roof has an eave; please check it.'})
                    elif kind == 'dormer' and _SIDES[side].startswith(section['ridge']):
                        flags.append({'block': key, 'side': side, 'text':
                                      f'{place}: the {side} side shows a dormer where this roof has an end; please check it.'})
        sections.append(section)

    # Historical drafts did not identify printed pitches. A visible relative
    # slope can still correct those numbers when the photo gives a pitch.
    legacy_pitches = {i for i, section in enumerate(sections)
                      if section['pitch_source'] == 'drawn' and i not in printed_pitches and i not in fixed
                      and blocks[i]['id'] not in measured_blocks
                      and not (blocks[i].get('carried_pitch') or blocks[i].get('wing_profile'))}
    photo_pitches = set()
    for i, block in enumerate(blocks):
        obs = observations.get(block['id'], {})
        relative = obs.get('slope_vs_neighbours')
        if i not in legacy_pitches or relative not in ('lower', 'steeper'):
            continue
        for j, neighbour in enumerate(blocks):
            if i == j or not _neighbours(block['rect'], neighbour['rect']):
                continue
            own = _number(obs.get('pitch'), None)
            other = _number(observations.get(neighbour['id'], {}).get('pitch'), None)
            if own is None:
                continue
            direction = 1 if relative == 'lower' else -1
            if direction * (sections[i]['pitch'] - sections[j]['pitch']) >= 0:
                photo_pitches.add(i)
                if (j in legacy_pitches and other is not None
                        and direction * (_pitch(own) - sections[j]['pitch']) >= 0
                        and direction * (_pitch(own) - _pitch(other)) < 0):
                    photo_pitches.add(j)
    for i in photo_pitches:
        sections[i]['pitch'] = _pitch(observations[blocks[i]['id']]['pitch'])
        sections[i]['pitch_source'] = 'photos'

    if gable_pitches:
        for i, (block, section) in enumerate(zip(blocks, sections)):
            reading = gable_pitches.get(section['id'])
            if not reading or i in fixed:
                continue
            members = [b for b in (gables.get('blocks') or blocks)
                       if b['id'] in block.get('members', [])]
            if block.get('wing_profile'):
                members = [{**b, 'wing_profile': True} for b in members]
            line, applied = apply_gable(section, reading, evidence.get(block['id'], {}),
                members=members, floors=gables.get('floors'), house=gables.get('house'),
                height=measured_blocks.get(block['id']),
                observed_sides=observations[block['id']].get('sides', {}) if block['id'] in observations else None,
                measured_ends=measured_blocks.get(block['id'], {}).get('ends'))
            if line:
                gable_lines[block['id']] = line
            if applied:
                gable_locked.add(i)
                measured_pitches.pop(i, None)
                for side, end in _SIDES.items():
                    if end in reading['ends'] and end.startswith(section['ridge']):
                        observations.setdefault(block['id'], {}).setdefault('sides', {})[side] = {'kind': 'gable_end'}
                        cross_gables[block['id']] = [s for s in cross_gables[block['id']] if s != side]
            elif section.get('pitch_source') in ('drawn', 'elevation'):
                printed_pitches.add(i)
        gable_lines.update(_follow_gable_neighbours(blocks, sections, baseline, gable_locked,
                           fixed | printed_pitches | set(measured_pitches)
                           | {i for i, s in enumerate(sections) if s['id'] in gable_pitches}, gables))
    _share_measured_heights(blocks, sections, measured_pitches)
    locked_slopes = set(measured_pitches) | gable_locked | {i for i, block in enumerate(blocks)
                                            if block.get('carried_pitch') or block.get('wing_profile')}
    _inherit_unseen(blocks, sections, observations, fixed | known_forms | locked_slopes)
    wholly_unseen = set()
    for i, (block, section) in enumerate(zip(blocks, sections)):
        if i in fixed:
            continue
        obs = observations.get(block['id'], {})
        if section['kind'] in ('gable', 'hip'):
            flags.extend(_end_flags(block, blocks, section, obs, plan_ends_by_block[block['id']]))
        if i not in known_forms and all(
                obs.get('sides', {}).get(side, {}).get('kind', 'hidden') in _UNSEEN for side in _SIDES):
            wholly_unseen.add(block['id'])
            if not any(f['block'] == block['id'] for f in flags):
                flags.append({'block': block['id'], 'text':
                              f'{_place(block, blocks)} was not visible in the photos; please check its roof form.'})
    for i in sorted(_align_ridges(sections, fixed | printed_pitches | locked_slopes) - fixed):
        block = blocks[i]
        # Keep the single review line promised for a wholly unseen block.
        text = f'{_place(block, blocks)}: its ridge could not line up with its neighbours; please check its slope.'
        unseen_flag = next((f for f in flags if f['block'] == block['id']
                            and block['id'] in wholly_unseen), None)
        if unseen_flag:
            unseen_flag['text'] += ' Its ridge could not line up with its neighbours; please check its slope.'
        else:
            flags.append({'block': block['id'], 'text': text})
    for i, (block, section) in enumerate(zip(blocks, sections)):
        if i in fixed or observations.get(block['id'], {}).get('slope_vs_neighbours') != 'same':
            continue
        for j, other in enumerate(sections):
            if (i != j and observations.get(blocks[j]['id'], {}).get('slope_vs_neighbours') == 'same'
                    and _neighbours(section['rect'], other['rect'])
                    and abs(section['plate'] - other['plate']) <= 1
                    and _ridge(section)[1] > _ridge(other)[1] + 6):
                # A wholly unseen block already has its single review line.
                text = f'{_place(block, blocks)} stands more than six feet above a neighbouring ridge; please check its height.'
                unseen_flag = next((f for f in flags if f['block'] == block['id']
                                    and block['id'] in wholly_unseen), None)
                if unseen_flag:
                    unseen_flag['text'] += ' ' + text
                else:
                    flags.append({'block': block['id'], 'text':
                                  text})
                break

    dormers = []
    for i, (block, section) in enumerate(zip(blocks, sections)):
        if section['kind'] in ('gable', 'hip'):
            own_dormers = _dormers(block, section, observations.get(block['id'], {}).get('sides', {}),
                                    evidence.get(block['id'], {}), flags if i not in fixed else [],
                                    _place(block, blocks), cross_gables[block['id']])
            for dormer in own_dormers:
                reading = gable_pitches.get(dormer['id'])
                target = next((d for d in evidence.get(block['id'], {}).get('dormers', [])
                               if d.get('drawn_gable') == dormer.get('drawn_gable')
                               and _number(d.get('pitch'), None) is not None), {}) if gable_pitches and i not in fixed else {}
                if target:
                    dormer.update(pitch=target['pitch'], pitch_source=target.get('pitch_source', 'drawn'))
                    if target.get('pitches'):
                        dormer['pitches'] = deepcopy(target['pitches'])
                if reading and i not in fixed:
                    if not target:
                        # A pitch copied from a printed parent is not printed
                        # evidence for this cross gable's own slope.
                        dormer['pitch_source'] = 'default'
                    line, _ = apply_gable(dormer, reading, {}, protected=i in fixed)
                    if line:
                        gable_lines.setdefault(block['id'], line)
            dormers.extend(own_dormers)
    # A completely unseen roof gets one review line, including any other checks.
    for key in wholly_unseen:
        mine = [f for f in flags if f['block'] == key]
        if len(mine) > 1:
            mine[0]['text'] = ' '.join(f['text'] for f in mine)
            mine[0]['sides'] = list(dict.fromkeys(side for f in mine for side in f.get('sides', [])))
            flags = [f for f in flags if f['block'] != key or f is mine[0]]
    fixed_keys = {blocks[i]['id'] for i in fixed}
    live_keys = {block['id'] for block in blocks}
    for flag in photo_flags:
        if flag['block'] in fixed_keys or flag['block'] not in live_keys:
            continue
        previous = next((item for item in flags if item['block'] == flag['block']), None)
        if previous is None:
            flags.append(flag)
            continue
        previous['text'] += ' ' + flag['text']
    for block in blocks:
        if not measurements and not block.get('wing_flag'):
            continue
        key = block['id']
        mine = [f for f in flags if f['block'] == key]
        if mine:
            mine[0]['text'] = _dedupe_photo_flag(' '.join(f['text'] for f in mine), _place(block, blocks))
            flags = [f for f in flags if f['block'] != key or f is mine[0]]
    if gable_pitches:
        for i, block in enumerate(blocks):
            if f'roof-{block["id"]}' not in gable_pitches and block['id'] not in gable_lines:
                continue
            key = block['id']
            # A successful edge measurement supersedes failed height/pitch
            # attempts. Other still-relevant observations share one line.
            mine = [f for f in flags if f['block'] == key and not any(term in f['text'].lower()
                    for term in ('could not measure', 'too uncertain', 'put the ridge at'))]
            if key in gable_lines:
                mine = [{'block': key, 'text': gable_lines[key]}]
            flags = [f for f in flags if f['block'] != key]
            if mine:
                flags.append({**mine[0], 'text': ' '.join(dict.fromkeys(f['text'] for f in mine))})
    return sections + dormers, flags


def _share_measured_heights(blocks, sections, measured):
    """Share the height of adjoining, collinear ridges with compatible intervals."""
    pending = set(measured)
    while pending:
        i = min(pending)
        pending.remove(i)
        section = sections[i]
        if section['kind'] != 'gable' or blocks[i].get('members'):
            continue
        along = 0 if section['ridge'] == 'x' else 1
        group, joining = [i], [i]
        while joining:
            k = joining.pop()
            for j in sorted(pending):
                other = sections[j]
                if (other['kind'] != 'gable' or blocks[j].get('members') or other['ridge'] != section['ridge']
                        or not _neighbours(sections[k]['rect'], other['rect'], along)
                        or abs(_ridge(other)[0] - _ridge(section)[0]) > .01
                        or any(abs(measured[j]['height'] - measured[n]['height'])
                               > hypot(measured[j]['error'], measured[n]['error']) for n in group)):
                    continue
                pending.remove(j)
                group.append(j)
                joining.append(j)
        if len(group) == 1:
            continue
        height, _ = weighted_estimate((measured[j]['height'], measured[j]['error']) for j in group)
        pitches = {}
        for j in group:
            rect = sections[j]['rect']
            axis = 1 - along
            pitches[j] = 24 * (height - sections[j]['plate']) / (rect[axis + 2] - rect[axis])
        if all(3 <= pitch <= 14 for pitch in pitches.values()):
            for j, pitch in pitches.items():
                sections[j]['pitch'] = pitch
