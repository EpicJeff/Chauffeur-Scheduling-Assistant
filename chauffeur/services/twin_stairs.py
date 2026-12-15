"""Plan-foot stair holes and stacking rules, mirrored by twin_ceilings/local_ops."""
import math

FLOOR_SLAB_FT = 0.8
HEADROOM_FT = 80 / 12
SOLID_ABOVE = 'Use closed or open for a stair above another flight.'
FOOT_OVER = 'The foot of this stair is over the opening below.'
RAILING_DEFAULTS = {'look': 'wood_spindles', 'left': 'auto', 'right': 'auto', 'guard': True}
RAILING_MESSAGE = 'Choose a railing look and sides.'


def stair_railing(value):
    """Validate a whole railing value, filling only omitted keys."""
    if not isinstance(value, dict) or value.keys() - RAILING_DEFAULTS.keys():
        raise ValueError(RAILING_MESSAGE)
    railing = {**RAILING_DEFAULTS, **value}
    if (not isinstance(railing['look'], str)
            or railing['look'] not in ('posts', 'wood_spindles', 'metal_spindles', 'knee_wall')
            or any(not isinstance(railing[side], str) or railing[side] not in ('auto', 'wall', 'open', 'none')
                   for side in ('left', 'right'))
            or type(railing['guard']) is not bool):
        raise ValueError(RAILING_MESSAGE)
    return railing


def stair_opening(stair, inset=0, cut=None):
    dx, dy = (stair['to'][i] - stair['from'][i] for i in (0, 1))
    run = math.hypot(dx, dy)
    rise = stair['rise_to'] - cut['start'] if cut else 0
    u0 = 0
    if stair.get('opening') == 'headroom' and cut and run > 0 and rise > 0 and stair.get('risers', 0) > 0:
        step, pitch = rise / stair['risers'], rise / run
        nosing = 1 / 12 if stair.get('style') == 'closed' else 0
        u0 = max(0, min(run, (cut['elevation'] - FLOOR_SLAB_FT - HEADROOM_FT - cut['start'] - step) / pitch - nosing))
    if not (run - u0 > 2 * inset and stair['width'] > 2 * inset):
        return []
    nx, ny = -dy / run * (stair['width'] / 2 - inset), dx / run * (stair['width'] / 2 - inset)
    a = [stair['from'][0] + dx / run * (u0 + inset), stair['from'][1] + dy / run * (u0 + inset)]
    b = [stair['to'][0] - dx / run * inset, stair['to'][1] - dy / run * inset]
    return [[a[0] + nx, a[1] + ny], [b[0] + nx, b[1] + ny],
            [b[0] - nx, b[1] - ny], [a[0] - nx, a[1] - ny]]


def pair_blocked(building, stair, other, rule):
    from services.twin_model import _overlap
    if stair['id'] == other['id'] or any(s.get('state') in ('ghost', 'proposal') for s in (stair, other)):
        return False
    levels = {l['id']: l['elevation'] for l in building['levels']}
    start, below = levels.get(stair['level']), levels.get(other['level'])
    if start is None or below is None or not below < start <= other['rise_to']:
        return False
    hole = stair_opening(other, cut={'start': below, 'elevation': start})
    if not hole:
        return False
    if rule == 'solid':
        if stair.get('style', 'solid') != 'solid':
            return False
        footprint = stair_opening(stair)
    else:
        n = stair.get('risers') or math.ceil((stair['rise_to'] - start) / (7.5 / 12))
        first = {**stair, 'to': [stair['from'][i] + (stair['to'][i] - stair['from'][i]) / n for i in (0, 1)]}
        footprint = stair_opening(first)
    return bool(footprint and _overlap(footprint, hole) > 1e-6)


def stacking_problem(building, previous=None):
    old = {s['id']: s for s in (previous or {}).get('stairs', [])}

    def unchanged(stair):
        before = old.get(stair['id'])
        if before is None:
            return False
        def geometry(b, s):
            return [s.get(k) for k in ('level', 'from', 'to', 'width', 'rise_to', 'risers')] + [
                s.get('style', 'solid'), s.get('opening', 'full'), s.get('state', 'settled'),
                next((l['elevation'] for l in b['levels'] if l['id'] == s['level']), None)]
        return geometry(building, stair) == geometry(previous, before)

    for rule, message in (('solid', SOLID_ABOVE), ('foot', FOOT_OVER)):
        for stair in building.get('stairs', []):
            for other in building.get('stairs', []):
                if not pair_blocked(building, stair, other, rule):
                    continue
                # Like the local wall check, an already broken pair does not
                # block unrelated edits to an older plan.
                if (unchanged(stair) and unchanged(other)
                        and pair_blocked(previous, old[stair['id']], old[other['id']], rule)):
                    continue
                return message
    return None
