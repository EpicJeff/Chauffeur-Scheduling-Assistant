"""Geometry checks for roofs that start on the ground storey's walls."""

from math import floor, hypot

from services import twin_roof_derive as derive, twin_roof_photos as photos
from services.twin_model_roofs import ownership_rect, valley_extended
from services.twin_model_supports import is_supported
from services.twin_roof_issues import _end_kind, _planes


DRAFT_FLAG = 'The drawing notes put this roof on the ground floor walls, with the upstairs rooms inside it. Check it.'
PHOTO_FLAG = 'The photos show one roof over these rooms, but I could not measure it. Check its height.'


def draft_spans(blocks, sections):
    lower = [b for b in blocks if b.get('storey') == 'lower']
    upper = [b for b in blocks if b.get('storey') == 'upper']
    for source in sections:
        plate, ridge = derive._number(source.get('plate'), None), source.get('ridge')
        if (plate is None or ridge not in ('x', 'y') or source.get('kind') not in ('gable', 'hip')
                or source.get('dormer_of') or source.get('parent_block_rect') or is_supported(source)
                or source.get('state') == 'ghost' or source.get('gambrel')):
            continue
        below = [b for b in lower if abs(plate - b['plate']) <= 1 and covers(source, b, .8)]
        for wing in upper:
            if wing['plate'] - plate < 3 or not covers(source, wing, .8):
                continue
            # A broad source can reach other wings. Only take the ground
            # blocks connected to this one, then let span_block test the union.
            members, pending = [wing], below[:]
            while attached := [b for b in pending if any(derive._shared_edge(
                    b['rect'], m['rect'], gap_tolerance=1e-6) for m in members)]:
                members.extend(attached)
                pending = [b for b in pending if b not in attached]
            span = photos.span_block(members, blocks, ridge=ridge)
            if span is None and not derive.has_drawn_roof_form(source):
                # Some ground rooms join the wing end to end. Validate that
                # rectangular union along the other block-partition axis.
                span = photos.span_block(members, blocks, ridge='yx'[photos._AXIS[ridge]])
                if span:
                    span['ridge'] = ridge
            if span:
                yield span, members, source


def covers(section, block, fraction):
    return photos._overlap(section['rect'], block['rect']) >= fraction * photos._area(block['rect'])


def profile(section):
    return {k: section[k] for k in ('kind', 'ridge', 'ends', 'pitch', 'pitches', 'pitch_source') if k in section}


def clears(section, members, floors):
    return photos.clears_upper_floor(section, members, floors, allowance=section['pitch'] / 12)


def opening_above(section, wing, house, floors, *, before=None):
    """True if the roof covers an upstairs opening that the roof before it left clear."""
    covered = _covered_openings(section, wing, house, floors)
    if covered and before and before.get('kind') in ('gable', 'hip') and before.get('ridge'):
        covered -= _covered_openings(before, wing, house, floors)
    return bool(covered)


def _covered_openings(section, wing, house, floors):
    along = photos._AXIS[section['ridge']]
    across = 1 - along
    rect = wing['rect']
    walls = {w['id']: w for w in house.get('walls', []) if w.get('exterior')
             and w['level'] == wing['level'] and w.get('state') != 'ghost'}
    planes, covered = _planes(section), set()
    for number, opening in enumerate(house.get('openings', [])):
        wall = walls.get(opening.get('wall'))
        src = opening.get('src', {})
        if (not wall or opening.get('state') in ('ghost', 'proposal')
                or src and not (src.get('person') or (src.get('step') or '').startswith('draft'))):
            continue
        start, end = wall['from'], wall['to']
        ray = [end[i] - start[i] for i in (0, 1)]
        end_wall = abs(ray[along]) <= abs(ray[across])
        normal = along if end_wall else across
        edge = int(start[normal] + end[normal] > rect[normal] + rect[normal + 2])
        if end_wall and _end_kind(section, section['ridge'] + str(edge)) == 'gable':
            continue
        length = hypot(*ray)
        if not length:
            continue
        head = floors[wall['level']] + opening['head']
        width = opening.get('width', 0) / 2
        for at in (opening['at'] - width, opening['at'] + width):
            point = [start[i] + ray[i] * at / length for i in (0, 1)]
            if not all(rect[i] - .5 <= point[i] <= rect[i + 2] + .5 for i in (0, 1)):
                continue
            outside = -1 if point[normal] < (rect[normal] + rect[normal + 2]) / 2 else 1
            point[normal] += outside * wall.get('thickness', .5) / 2
            if head > min(a * point[0] + b * point[1] + c for a, b, c in planes) + 1e-6:
                covered.add(number)
    return covered


def widen(span, members, section, blocks, roofs, house, floors, measurements, sides, owners):
    """Move the eaves to an adjoining upper roof where the lower walls carry them."""
    along = photos._AXIS[span['ridge']]
    across = 1 - along
    rect = span['rect']
    depth = rect[across + 2] - rect[across]
    wing = next(b for b in members if b['storey'] == 'upper')
    side = wing['rect'][across + 2] - wing['rect'][across]
    main = []
    for b in blocks:
        other = b['rect']
        roof = roofs[b['id']]
        if (b in members or b['level'] != wing['level'] or roof.get('ridge') != span['ridge']
                or not derive._shared_edge(wing['rect'], other, along)
                or min(other[across + 2], wing['rect'][across + 2])
                - max(other[across], wing['rect'][across]) < side / 2):
            continue
        moves = rect[across] - other[across], other[across + 2] - rect[across + 2]
        if min(moves) >= 0 and max(moves) > 0:
            main.append((sum(moves), b['id'], moves, roof))
    if not main:
        return None
    _, _, moves, roof = min(main)
    if max(moves) > depth / 2:
        return None
    widened = list(rect)
    strips = []
    for i, move in zip((across, across + 2), moves):
        if move == 0:
            continue
        strip = list(rect)
        widened[i] = roof['block'][i]
        strip[across], strip[across + 2] = sorted((widened[i], rect[i]))
        strips.append(strip)
        supporting = sum(photos._overlap(strip, b['rect']) for b in blocks
                         if b['level'] == span['level'] and abs(b['plate'] - span['plate']) <= 1e-6)
        if (supporting < .9 * photos._area(strip) or any(photos._overlap(strip, b['rect'])
                for b in blocks if b.get('storey') == 'upper')):
            return None
    candidate = {**section, 'rect': widened}
    owner = next((item for item in owners if _same_block(item.get('block') or item['rect'], widened)
                  and not covers(span, {'rect': item.get('block') or item['rect']}, 1)), None)
    if owner:
        # Recover the carrier of a previous person choice on a refit. As
        # with other saved choices, its geometry determines wall coverage.
        owned = {**candidate, **owner, 'level': span['level']}
        if owned['kind'] == 'shed' and 'low_side' not in owned:
            owned['low_side'] = 'y0' if owned['ridge'] == 'x' else 'x0'
        if 'kind' in owner and 'ends' not in owner:
            owned.pop('ends', None)
        return {**span, 'rect': widened, 'wing_profile': profile(owned), 'wing_owner': owner,
                'wing_strips': strips,
                'wing_clears': photos.clears_upper_floor(owned, members, floors)}
    forms = [candidate]
    if not derive.has_drawn_roof_form(section):
        # A guessed hip at the end hidden by the taller body can end in a
        # gable there, as with a measured span.
        seen_ends = {end: derive._STYLES[sides[side]['kind']] for side, end in derive._SIDES.items()
                     if end.startswith(span['ridge']) and sides.get(side, {}).get('kind') in derive._STYLES}
        ends = dict.fromkeys((span['ridge'] + '0', span['ridge'] + '1'), section['kind']) | section.get('ends', {})
        for slot in (0, 1):
            end = span['ridge'] + str(slot)
            if end not in seen_ends and photos._covered_end({**span, 'rect': widened}, blocks, slot):
                ends[end] = 'gable'
        # The drawing can guess a hip at an unseen end. If it would cut
        # through the upstairs rooms, try the usual gable for an unseen end.
        fallback = dict.fromkeys(ends, 'gable') | seen_ends
        forms = []
        for styles in (ends | seen_ends, fallback):
            kind, resolved = derive.ridge_form('gable', span['ridge'], styles)
            form = {**candidate, 'kind': kind, 'ends': resolved}
            if form not in forms:
                forms.append(form)
    trials = []
    for form in forms:
        if form['pitch_source'] in ('default', 'photos'):
            inherited = {**form, 'pitch': roof['pitch'], 'pitch_source': 'default'}
            inherited.pop('pitches', None)
            trials.append((inherited, True))
            # Borrow the main pitch when it clears. For an edited main pitch,
            # then try the smallest steeper whole pitch up to 14:12.
            if roof['pitch_source'] == 'person':
                trials.extend(({**inherited, 'pitch': pitch}, False)
                              for pitch in range(floor(roof['pitch']) + 1, 15))
        trials.append((form, False))
    candidate, inherited = next(((trial, copied) for trial, copied in trials
                                 if clears(trial, members, floors)
                                 and not any(opening_above(trial, b, house, floors)
                                             for b in members if b['storey'] == 'upper')), (None, False))
    if candidate is None or photos.contradicts_span(span, members, measurements, floors, section=candidate):
        return None
    flag = DRAFT_FLAG + ' I lined its eaves up with the main roof.'
    if inherited:
        flag += " I used the main roof's pitch."
    return {**span, 'rect': widened, 'wing_profile': profile(candidate), 'wing_strips': strips,
            'wing_flag': flag}


def extend_valleys(blocks, sections, measurements, protected=(), choices=()):
    """Take an exposed lower cross-gable end to the widened wing's roof plane."""
    for wing, carrier in zip(blocks, sections):
        strips = wing.get('wing_strips')
        if not strips or not carrier.get('ridge'):
            continue
        authored = next((s for s in protected if s.get('block') and not s.get('dormer_of')
                         and _same_block(s['block'], wing['rect'])), None)
        if authored:
            carrier = authored
        if not carrier.get('ridge'):
            continue
        along = photos._AXIS[carrier['ridge']]
        axis = 1 - along
        rect = carrier['rect']
        other_roofs = [s for s in protected if s is not authored and not s.get('dormer_of')
                       and not _same_block(ownership_rect(s), wing['rect'])]
        other_choices = [c for c in choices if not _same_block(c['rect'], wing['rect'])]
        for block, roof in zip(blocks, sections):
            if (roof['kind'] != 'gable' or roof['level'] != carrier['level'] or roof.get('gambrel')
                    or roof.get('ridge') == carrier['ridge']
                    or block.get('members') or block['id'] in measurements.get('blocks', {})
                    or any(photos._overlap(ownership_rect(s), block['rect'])
                           and not _owns_cross_gable(s, block) for s in other_roofs)
                    or any(not _same_block(c['rect'], block['rect']) and photos._overlap(c['rect'], block['rect'])
                           for c in other_choices)
                    or not any(photos._overlap(s, block['rect']) for s in strips)):
                continue
            own = block['rect']
            centre, top = derive._ridge(roof)
            if not rect[along] < centre < rect[along + 2]:
                continue
            # Solve the interval where all the wing planes are above the
            # cross-gable ridge. Its first point closes the open end.
            lo, hi = rect[axis], rect[axis + 2]
            for plane in _planes(carrier):
                rise = plane[axis]
                delta = top - plane[along] * centre - plane[2]
                if rise > 0:
                    lo = max(lo, delta / rise)
                elif rise < 0:
                    hi = min(hi, delta / rise)
                elif delta > 0:
                    break
            else:
                if lo > hi:
                    continue
                for i, end, target in ((axis + 2, 1, lo), (axis, 0, hi)):
                    if (roof.get('ends', {}).get(roof['ridge'] + str(end), 'gable') == 'gable'
                            and rect[axis] <= own[i] <= rect[axis + 2]
                            and (target - roof['rect'][i]) * (1 if end else -1) > 0
                            and (own[axis] < rect[axis] if end else own[axis + 2] > rect[axis + 2])):
                        roof['rect'] = list(roof['rect'])
                        roof['rect'][i] = target
                        roof['valley_rect'] = list(roof['rect'])
                        ends = roof.setdefault('valley_edges', [])
                        if i not in ends:
                            ends.append(i)


def _owns_cross_gable(section, block):
    if not section.get('block') or ('valley_rect' in section and not valley_extended(section, section['rect'])):
        return False
    if 'valley_rect' not in section and section['rect'] != section['block']:
        return False
    return _same_block(section['block'], block['rect'])


def _same_block(a, b):
    return all(abs(x - y) <= 1 for x, y in zip(a, b))
